(function () {
  "use strict";

  // The same versioned asset runs as a dedicated worker and as the UI.
  // This also works for minimal exports which ship only this one script.
  var inWorker = typeof document === "undefined";
  if (!inWorker && !window.FURA_STATIC) return;

  var indexPromise = null;
  var pages = new Map();
  var latest = new Map();

  function loadIndex(searchUrl) {
    if (!indexPromise) {
      indexPromise = fetch(searchUrl, {referrerPolicy: "no-referrer"})
        .then(function (response) {
          if (!response.ok) throw new Error("search index unavailable");
          return response.json();
        })
        .then(function (payload) {
          if (!Array.isArray(payload.entries)) throw new Error("invalid search index");
          return payload.entries;
        })
        .catch(function (error) {
          indexPromise = null;
          throw error;
        });
    }
    return indexPromise;
  }

  // Large sites ship a title directory, a heading directory, and independently
  // cached excerpt blocks. Keep the public search.json contract as a fallback.
  var blocks = new Map();
  var useLegacyIndex = false;
  var outlinedEntries;
  var fullEntries = [];

  function readBlock(url) {
    if (!blocks.has(url)) {
      blocks.set(url, (async function () {
        var response = await fetch(url, {referrerPolicy: "no-referrer"});
        if (!response.ok || !response.body) throw new Error("Missing search data");
        var stream = response.body.pipeThrough(new DecompressionStream("gzip"));
        return new Response(stream).json();
      })());
    }
    return blocks.get(url);
  }

  function accepts(entry, filters) {
    return !filters || ((!filters.section || (entry.section || "Documentation") === filters.section) &&
      (!filters.edition || (entry.edition || "latest") === filters.edition) &&
      (!filters.mount || entry.mount === filters.mount) &&
      (!filters.tag || (entry.tags || []).includes(filters.tag)));
  }

  function stale(request) {
    return latest.get(request.kind) !== request.id;
  }

  async function readCompact(request) {
    var {readerIndex, kind, query, filters} = request;
    var {entries, headings, parts} = await readBlock(readerIndex);
    // Suggestions prioritize navigational matches. Full results always search
    // every relevant body, even when the title list alone fills the first page.
    var needle = query.trim().toLowerCase();
    const word = shortWord(needle);
    const names = text => word ? word.test(text) : text.toLowerCase().includes(needle);
    if (stale(request) || (kind === "page" && !needle) ||
        (kind === "suggest" && entries.filter(e => names(e.title)).length >= 6)) {
      return entries;
    }
    var outlines = await readBlock(new URL(headings, readerIndex).href);
    var outlined = outlinedEntries ??= entries.map((entry, i) => ({...entry, sections: outlines[i]}));
    if (stale(request) || (kind === "suggest" && outlined.some(entry =>
        names(entry.title) || entry.sections.some(section => names(section.heading || ""))))) return outlined;

    var queue = parts.filter(([start, count]) => !fullEntries[start] &&
      (!filters || entries.slice(start, start + count).some(entry => accepts(entry, filters))));
    async function fill() {
      while (queue.length && !stale(request)) {
        var [start, count, file] = queue.shift();
        var rows = await readBlock(new URL(file, readerIndex).href);
        if (rows.length !== count) throw new Error("Incomplete search data");
        for (var i = 0; i < count; i++) {
          var entry = {...outlined[start + i]};
          var [snippet, bodies] = rows[i];
          entry.snippet = snippet;
          entry.sections = entry.sections.map((section, n) => ({...section, body: bodies[n]}));
          fullEntries[start + i] = entry;
        }
      }
    }
    await Promise.all(Array.from({length: Math.min(queue.length, 4)}, fill));
    return outlined.map((entry, i) => fullEntries[i] || entry);
  }

  async function entriesFor(request) {
    if (!useLegacyIndex && request.readerIndex && typeof DecompressionStream !== "undefined") {
      try {
        return await readCompact(request);
      } catch {
        // A partially deployed site can still serve the stable public index.
        useLegacyIndex = true;
        blocks.clear();
        outlinedEntries = null;
        fullEntries = [];
      }
    }
    return loadIndex(request.searchUrl);
  }

  function tokenize(query) {
    return query
      .toLowerCase()
      .split(/[^\p{L}\p{N}_]+/u)
      .filter(function (term) {
        return term.length > 1;
      });
  }

  function namesRole(section, needle) {
    if (!section.role_terms) return false;
    var query = " " + needle.trim().replace(/\s+/g, " ") + " ";
    return section.role_terms.some(function (term) {
      return query.includes(" " + term.toLowerCase().trim().replace(/\s+/g, " ") + " ");
    });
  }

  // A full phrase in one section should beat isolated words in many sections.
  function hasPhrase(text, needle) {
    return /\s/.test(needle) && (text || "").toLowerCase().includes(needle);
  }

  var operationTitle = /^(GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS|TRACE) (\/.*)$/;

  // For otherwise equivalent route matches, prefer the named resource and
  // short paths. Alphabetical method ordering would fill the palette with DELETE.
  function routeRelevance(title, needle) {
    var match = operationTitle.exec(title);
    if (!match) return 0;
    var path = match[2].toLowerCase();
    if (!path.includes(needle)) return 0;
    var segments = path.split("/").filter(part => part && !part.startsWith("{"));
    var name = needle.replace(/^\//, "");
    return (segments.at(-1) === name ? 6 : 0) + (segments[0]?.startsWith(name) ? 3 : 0)
      + (match[1] === "GET" ? 1 : 0) + 1 / (1 + path.length);
  }

  // Rank the page and choose its destination in one pass. A heading match
  // contributes once per query term to the page, once to the section.
  function rankEntry(entry, needle, terms, word, setup) {
    var title = (entry.title || "").toLowerCase();
    var desc = (entry.description || "").toLowerCase();
    var snippet = (entry.snippet || "").toLowerCase();
    let whole = word && (word.test(title) || word.test(desc) || word.test(snippet));
    var leadingTitle = title === needle || title.startsWith(needle + " ");
    var total = title.includes(needle) ? 20 : 0;
    if (leadingTitle) total += 32;
    terms.forEach(function (term) {
      if (title.includes(term)) total += 8;
      if (desc.includes(term)) total += 5;
      if (snippet.includes(term)) total += 2;
    });
    var best = null;
    var roleMatch = false;
    var headingMatches;
    var phraseCounted = false;
    var bodyMatches;
    var multi = /\s/.test(needle);
    (entry.sections || []).forEach(function (section) {
      var heading = (section.heading || "").toLowerCase();
      // Fold the longest field once for subsequent keystrokes.
      var body = section.body ? (section.foldedBody ??= section.body.toLowerCase()) : "";
      if (word && !whole && ((heading.includes(needle) && word.test(heading)) ||
          (body.includes(needle) && word.test(body)))) whole = true;
      var role = namesRole(section, needle);
      var exact = heading.includes(needle);
      var score = exact ? 12 : 0;
      // A concrete command is useful even on sites without an install page.
      const command = setup && /(?:^|\n)(?:python -m |uv )?pip install [a-z0-9]/.test(body);
      // A long API reference can repeat the same word in dozens of symbols.
      // Count each heading signal once, but still compare every destination.
      if (exact && !phraseCounted) {
        total += score * terms.length;
        phraseCounted = true;
      }
      if (role) {
        roleMatch = true;
        score = 14 + ((" " + needle + " ").includes(" " + heading + " ") ? 12 : 0);
      }
      terms.forEach(function (term) {
        var inBody = body.includes(term);
        // Repeated boilerplate across sections is one piece of evidence
        // for the page. Still score each section to choose its own anchor.
        var headingPoints = heading.includes(term) ? 8 : 0;
        if (headingPoints && !headingMatches?.has(term)) {
          (headingMatches ??= new Set()).add(term);
          total += headingPoints;
        }
        if (inBody && !bodyMatches?.has(term)) {
          (bodyMatches ??= new Set()).add(term);
          total += 3;
        }
        if (!role) score += headingPoints + (inBody ? 3 : 0);
        else if (inBody && !title.includes(term)) score += 3;
      });
      if (command) score += 16;
      var phrase = role || (multi && (exact || body.includes(needle)));
      if (score > 0 && (!best || (role && !best.role) ||
          (role === best.role && ((phrase && !best.phrase) ||
          (phrase === best.phrase && score > best.score))))) {
        best = { section: section, score: score, phrase: phrase, role: role, command };
      }
    });
    if (leadingTitle && !roleMatch) best = null;
    if (best && !best.phrase && multi && (title.includes(needle) || snippet.includes(needle))) best = null;
    var route = routeRelevance(entry.title, needle);
    return {
      entry: entry,
      exact: title === needle,
      whole: Boolean(whole),
      score: total + (best?.command ? 16 : 0) + (roleMatch ? 14 : 0) + (route >= 3 ? 12 : 0),
      route: route,
      phrase: Boolean(best && best.phrase) ||
        (multi && (title.includes(needle) || desc.includes(needle) || snippet.includes(needle))),
      sectionMatch: best,
    };
  }

  function resultSnippet(entry, needle, terms, sectionMatch) {
    if (sectionMatch && sectionMatch.section) {
      var heading = sectionMatch.section.heading || "";
      var body = sectionMatch.section.body || "";
      if (hasPhrase(body, needle)) {
        var offset = Math.max(0, body.toLowerCase().indexOf(needle) - 55);
        if (offset) body = "…" + body.slice(offset);
      }
      if (heading.toLowerCase() === entry.title.toLowerCase()) heading = "";
      if (heading && body) return heading + " — " + body.slice(0, 160);
      if (body) return body.slice(0, 180);
      if (heading) return heading;
    }
    if (hasPhrase(entry.snippet, needle)) return entry.snippet;
    if (entry.description) return entry.description;
    if (entry.snippet) return entry.snippet;
    var sections = entry.sections || [];
    for (var i = 0; i < sections.length; i++) {
      var bodyText = sections[i].body || "";
      var lower = bodyText.toLowerCase();
      if ((needle && lower.indexOf(needle) >= 0) || terms.some(function (t) { return lower.indexOf(t) >= 0; })) {
        return bodyText.slice(0, 180);
      }
    }
    return "";
  }

  // Match English questions as concepts, leaving literal identifiers,
  // partial words and other languages on the usual lookup path.
  function questionWords(text) {
    return tokenize((text || "").replace(/\btable of contents\b/gi, "toc"));
  }

  function questionTerms(needle) {
    if (!/^(how|what|where|when|why|which|can|should|could|does|is|are)\s/.test(needle) ||
        /\w\.\w/.test(needle)) return null;
    var words = questionWords(needle);
    var terms = new Set(words.filter(word =>
      !/^(how|what|where|when|why|which|can|should|could|do|does|did|is|are|my|we|you|your|the|an|to|as|at|in|on|of|for|with|from|and|it)$/.test(word)));
    if (!terms.size) return null;
    var forms = new Map();
    for (var term of terms) {
      if (term.length > 3 && !term.endsWith("ss")) {
        forms.set(term.endsWith("s") ? term.slice(0, -1) : term + "s", term);
      }
      if (term === "preview") forms.set("render", term);
      if (term === "start") forms.set("initiate", term);
      if (term === "toc") {
        forms.set("menu", term);
        forms.set("outline", term);
      }
    }
    for (var word of terms) forms.set(word, word);
    return forms;
  }

  // Each passage competes on its own. Repeated headings cannot accumulate
  // points, and a short opening sentence is stronger than scattered mentions.
  function rankQuestion(entry, needle, terms) {
    function matches(text) {
      var found = new Set();
      for (var word of questionWords(text)) {
        if (terms.has(word)) found.add(terms.get(word));
      }
      return found.size;
    }
    var title = matches(entry.title);
    var summary = matches(entry.description);
    var intro = matches(entry.snippet?.slice(0, 160));
    // Prefer terms next to one another in a title or description.
    // A list of unrelated topics can match as many words as a focused guide.
    var together = 0;
    for (var field of [entry.title, entry.description]) {
      var run = new Set();
      for (var word of questionWords(field)) {
        if (terms.has(word)) run.add(terms.get(word));
        else if (!/^(a|the|an|from|with|to|in|of|as|and|or|on|for)$/.test(word)) run.clear();
        together = Math.max(together, run.size);
      }
    }
    var score = 5 * title + 4 * summary + intro + 16 * together;
    var best = null;
    for (var section of entry.sections || []) {
      var role = namesRole(section, needle);
      var heading = matches(section.heading);
      var lead = matches(section.body?.split(/[.?!\n]/, 1)[0]);
      var phrase = (section.heading || "").toLowerCase() === needle;
      var points = 3 * heading + 4 * lead + matches(section.body) + (role ? 14 : 0);
      if (phrase) points += 12;
      if (points && (!best || points > best.score)) {
        best = {section, score: points, heading, role, phrase};
      }
    }
    var exact = (entry.title || "").toLowerCase() === needle;
    // Keep an answer at the top of its page when a section only echoes
    // incidental words. Explicit headings and named roles can stand alone.
    // A descriptive title can already name the task. Do not repeat it as
    // an answer fragment when the introduction uses the same heading.
    var atTop = exact || (title >= 2 &&
      (entry.title.endsWith("?") || best?.section.heading === entry.title));
    var specific = best && (best.role || best.phrase || best.heading >= 2 ||
      best.score > 3 * Math.max(title, summary, intro));
    return {
      entry: entry,
      exact: exact,
      score: score + (best?.score || 0),
      phrase: Boolean(best?.phrase || best?.role),
      sectionMatch: !atTop && specific ? best : null,
    };
  }

  // "pip" in a command beats "pipeline". Partial input remains searchable.
  function shortWord(needle) {
    return /^[a-z0-9]{2,4}$/.test(needle) ?
      new RegExp("(?:^|[^\\p{L}\\p{N}])" + needle + "(?![\\p{L}\\p{N}])", "iu") : null;
  }

  // Match the final route segment, never the host, mount or parent folders.
  // Keep this vocabulary in sync with the live catalog in search.py.
  function pageTerms(text) {
    return text.replace(/[-_\s]+/g, " ").trim()
      .replace(/\binstallation\b/g, "install")
      .replace(/\b(?:configure|configuration)\b/g, "config")
      .replace(/\bgetting started\b/g, "get started")
      .replace(/\bquick start\b/g, "quickstart");
  }

  function pageQuery(needle) {
    return pageTerms(needle.replace(/^how\s+(?:(?:do|can|should|would)\s+(?:i|we|you)|to)\s+/, "")
      .replace(/\?$/, "").replace(/^(?:python -m |uv )?pip install\b/, "install"));
  }

  const leafNames = new WeakMap();
  function pageMatch(entry, query) {
    if (!query || !entry.url || operationTitle.test(entry.title)) return 0;
    let leaf = leafNames.get(entry);
    if (leaf === undefined) {
      const path = entry.url.replace(/^(?:https?:)?\/\/[^/]+/i, "").split(/[?#]/, 1)[0].replace(/\/+$/, "");
      leaf = pageTerms(path.slice(path.lastIndexOf("/") + 1).toLowerCase());
      leafNames.set(entry, leaf);
    }
    if (!leaf) return 0;
    // A bare "cli" usually means the CLI guide. The literal "pkg.cli"
    // still names the module, even if both URLs end in /cli/.
    if (leaf === query) return /^\w+(?:\.\w+)+$/.test(entry.title) ? 1 : 2;
    // Keep qualifiers such as "wizard" or "plugins" meaningful. A package
    // name can precede or follow the task in a short navigational query.
    if (leaf !== "install" || !(" " + query + " ").includes(" install ")) return 0;
    const title = pageTerms((entry.title || "").toLowerCase()).split(" ");
    return query.split(" ").every(word => word === leaf || title.includes(word)) ? 2 : 0;
  }

  function searchEntries(entries, query, limit, language) {
    var needle = query.trim().toLowerCase();
    if (!needle) return [];
    var terms = tokenize(needle);
    if (!terms.length) terms = [needle];
    var question = questionTerms(needle);
    const target = pageQuery(needle);
    const setup = target === "install" || target === "pip";
    const word = shortWord(needle);
    return entries
      .map(function (entry) {
        const hit = question ? rankQuestion(entry, needle, question) : rankEntry(entry, needle, terms, word, setup);
        hit.page = pageMatch(entry, target);
        if (target === "pip" && hit.whole && pageMatch(entry, "install")) hit.score += 24;
        if (!hit.page && hit.sectionMatch?.section.heading && target.includes(" ")) {
          // "verify installation" also names the Verify heading on Installation.
          const heading = pageTerms(hit.sectionMatch.section.heading.toLowerCase());
          const topic = (" " + target + " ").replace(" " + heading + " ", " ").trim();
          if (topic !== target && pageMatch(entry, topic)) hit.score += 24;
        }
        if (hit.page) {
          hit.score += 32;
          if (!hit.sectionMatch?.role) hit.sectionMatch = null;
        }
        return hit;
      })
      .filter(function (hit) {
        return hit.score > 0;
      })
      .sort(function (a, b) {
        return Number(b.exact) - Number(a.exact) ||
          Number(b.page === 2) - Number(a.page === 2) ||
          Number(b.sectionMatch?.section.heading?.toLowerCase() === needle) -
            Number(a.sectionMatch?.section.heading?.toLowerCase() === needle) ||
          b.page - a.page ||
          Number(b.phrase) - Number(a.phrase) ||
          Number(b.entry.lang === language) - Number(a.entry.lang === language) ||
          Number(b.whole) - Number(a.whole) ||
          b.score - a.score || b.route - a.route ||
          (a.entry.title || "").localeCompare(b.entry.title || "");
      })
      .slice(0, limit || 12);
  }

  // Only read section bodies for visible rows that need an excerpt.
  function excerpt(hit, query) {
    if (hit.snippet) return hit.snippet;
    const needleText = query.trim().toLowerCase();
    if (needleText) {
      const match = [hit.sectionMatch?.section, ...(hit.entry.sections || [])].find(
        section => section?.body?.toLowerCase().includes(needleText));
      if (match) {
        const text = match.body.replace(/\s+/g, " ");
        const index = text.toLowerCase().indexOf(needleText);
        const from = Math.max(0, index - 35);
        return (from ? "…" : "") + text.slice(from, from + 180);
      }
    }
    if (!query.trim()) return hit.entry.snippet || "";
    var needle = query.trim().toLowerCase();
    var terms = tokenize(needle);
    return resultSnippet(hit.entry, needle, terms.length ? terms : [needle], hit.sectionMatch);
  }

  function pageUrl(entry, sectionMatch) {
    var url = new URL(entry.url || "/", self.location.origin);
    if (sectionMatch && sectionMatch.section.anchor) url.hash = sectionMatch.section.anchor;
    return url.pathname + url.search + url.hash;
  }

  function words(value) {
    try {
      value = decodeURIComponent(value);
    } catch {
      return "";
    }
    if (!/^[\p{L}\p{N}._ -]{1,80}$/u.test(value) || /[a-z0-9]{24,}/i.test(value)) return "";
    return value.replace(/[._ -]+/g, " ").trim().toLowerCase();
  }

  function graphLinks(entries, root, graph) {
    if (!graph) return [];
    var [ids, edges] = JSON.parse(graph);
    var index = ids.indexOf(root.node_id);
    if (index < 0) return [];
    var pages = new Map(entries.map(function (entry) { return [entry.node_id, entry]; }));
    var seen = new Map();
    for (var [source, target, parent] of edges) {
      if (source !== index && target !== index) continue;
      var outgoing = source === index;
      var page = pages.get(ids[outgoing ? target : source]);
      if (!page || page.lang !== root.lang || page.edition !== root.edition) continue;
      var relation = parent ? (outgoing ? "Parent page" : "Child page") :
        (outgoing ? "Links to" : "Linked from");
      if (!seen.has(page) || !parent) seen.set(page, relation);
    }
    return Array.from(seen).slice(0, 6).map(function (pair) {
      return [{title: pair[0].title, url: pageUrl(pair[0])}, pair[1]];
    });
  }

  function recover(entries, query, heading, slug, language) {
    var needle = query.toLowerCase();
    var hits = searchEntries(entries, query, entries.length, language);
    // An exact page title or slug beats incidental mentions in a long reference page.
    var ranked = new Map(hits.map(function (hit) { return [hit.entry, hit]; }));
    var exact = [];
    var anchors = [];
    for (var entry of entries) {
      var title = entry.title.toLowerCase() === needle;
      var tail = pageUrl(entry).split("/").filter(Boolean).pop();
      var section = heading && (entry.sections || []).find(function (part) {
        return words(part.anchor || "") === heading;
      });
      if (section) {
        var anchored = {entry: entry, sectionMatch: {section: section}, snippet: section.body};
        if (words(tail || "") === slug || entry.title.toLowerCase() === slug) anchors.unshift(anchored);
        else anchors.push(anchored);
        ranked.delete(entry);
      } else if (title || words(tail || "") === needle) {
        var match = {entry: entry, sectionMatch: null, snippet: entry.snippet};
        if (title) exact.unshift(match);
        else exact.push(match);
        ranked.delete(entry);
      }
    }
    return anchors.concat(exact, Array.from(ranked.values()));
  }

  // Keep the full index and at most one ranked list per paginated surface
  // here. Never clone the corpus, full section bodies or provenance to the UI.
  async function runSearch(request) {
    latest.set(request.kind, request.id);
    var entries = await entriesFor(request);
    // Several debounced requests can queue during the first download.
    if (stale(request)) throw new Error("Superseded search");
    var {kind, query, language, filters, fragment, slug, offset = 0} = request;
    var key = JSON.stringify([query, language, filters, fragment, slug]);
    var previous = pages.get(kind);
    var hits;
    if (previous && previous.key === key) {
      hits = previous.hits;
      query = previous.query;
    } else {
      if (kind === "recovery") {
        var heading = fragment && entries.some(function (entry) {
          return (entry.sections || []).some(function (part) {
            return words(part.anchor || "") === fragment;
          });
        });
        if (heading) query = fragment;
        hits = recover(entries, query, heading ? fragment : "", slug, language);
      } else {
        if (filters) {
          entries = entries.filter(entry => accepts(entry, filters));
        }
        hits = query ? searchEntries(entries, query, kind === "suggest" ? 6 : entries.length, language)
          : entries.map(function (entry) { return {entry: entry}; });
      }
      if (kind !== "suggest") pages.set(kind, {key: key, hits: hits, query: query});
    }
    // Title and heading matches already have context. Fetch a body block
    // only for visible matches that still need an excerpt.
    if (kind === "suggest" && request.readerIndex && !useLegacyIndex && hits.length &&
        typeof DecompressionStream !== "undefined") {
      const index = await readBlock(request.readerIndex);
      const needle = query.toLowerCase();
      await Promise.all(hits.slice(0, 6).map(async hit => {
        if (operationTitle.test(hit.entry.title) || hit.entry.title?.toLowerCase().includes(needle) ||
            hit.sectionMatch?.section.heading?.toLowerCase().includes(needle) ||
            hit.entry.description?.toLowerCase().includes(needle) ||
            hit.entry.sections?.some(part => part.body)) return;
        const position = index.entries.indexOf(hit.entry);
        const i = position < 0 ? outlinedEntries?.indexOf(hit.entry) : position;
        const block = index.parts.find(([start, count]) => i >= start && i < start + count);
        if (!block || stale(request)) return;
        try {
          const rows = await readBlock(new URL(block[2], request.readerIndex).href);
          const bodies = rows[i - block[0]][1];
          const match = bodies.find(body => body?.toLowerCase().includes(needle));
          if (match) hit.snippet = excerpt({entry: {sections: [{body: match}]}}, query);
        } catch {
          // The title and description still work during a partial export.
          return;
        }
      }));
      if (stale(request)) throw new Error("Superseded search");
    }
    var count = kind === "page" ? 30 : 6;
    const question = !offset && kind !== "recovery" && questionTerms(query.toLowerCase());
    var rows = hits.slice(offset, offset + count).map(function (hit, index) {
      var entry = hit.entry;
      // An operation-title match belongs at the editor, not an unrelated
      // repeated heading such as "Query parameters" or "External docs".
      var operation = operationTitle.test(entry.title);
      var sectionMatch = operation && kind === "suggest" ? null : hit.sectionMatch;
      var matched = sectionMatch && sectionMatch.section;
      let passage = "";
      if (!index && question && (!language || !entry.lang || entry.lang === language)) {
        passage = (matched ? matched.body : entry.snippet) || "";
        if (passage.length >= 240) {
          const lead = passage.slice(0, 240);
          const end = Math.max(lead.lastIndexOf(". "), lead.lastIndexOf(".\n"), lead.lastIndexOf("\n"));
          passage = end >= 24 ? lead.slice(0, end + 1).trim() : "";
        }
      }
      return {
        passage: passage.replace(/\n+/g, "\n") || undefined,
        entry: {title: entry.title, url: pageUrl(entry, sectionMatch), section: entry.section, lang: entry.lang, edition: entry.edition,
          description: (entry.description || "").slice(0, 200)},
        sectionMatch: matched ? {section: {heading: matched.heading}} : null,
        snippet: excerpt(hit, query).slice(0, 200),
      };
    });
    // Count the complete authorized result set, before pagination. A
    // section-limited search may not have fetched other sections' bodies.
    var facets = null;
    if (kind === "page" && query && !offset && !filters?.section) {
      facets = Object.create(null);
      for (const hit of hits) {
        const key = hit.entry.section || "Documentation";
        facets[key] = (facets[key] || 0) + 1;
      }
    }
    return {hits: rows, total: hits.length, query: query, facets: facets,
      links: kind === "recovery" && !offset && hits.length
        ? graphLinks(entries, hits[0].entry, request.graph) : []};
  }

  if (inWorker) {
    self.onmessage = async function (event) {
      var request = event.data;
      try {
        self.postMessage({id: request.id, result: await runSearch(request)});
      } catch {
        self.postMessage({id: request.id, error: true});
      }
    };
    return;
  }

  var basePath = window.FURA_STATIC.basePath || "";
  var searchUrl = new URL(window.FURA_STATIC.searchUrl || basePath + "/search.json", location.href).href;
  var readerIndex = window.FURA_STATIC.readerIndex &&
    new URL(window.FURA_STATIC.readerIndex, location.href).href;
  var script = document.currentScript?.src;
  var worker;
  var serial = 0;
  var pending = new Map();

  function fallback() {
    if (worker) worker.terminate();
    worker = null;
    for (var job of pending.values()) runSearch(job.request).then(job.resolve, job.reject);
    pending.clear();
  }

  function lookup(options) {
    var request = Object.assign({id: ++serial, searchUrl: searchUrl, readerIndex: readerIndex,
      language: document.documentElement.lang}, options);
    if (worker === undefined && script && window.Worker) {
      try {
        worker = new Worker(script, {name: "Furatena search"});
        worker.onerror = worker.onmessageerror = fallback;
        worker.onmessage = function (event) {
          var job = pending.get(event.data.id);
          if (!job) return;
          pending.delete(event.data.id);
          if (event.data.error) job.reject(new Error("Search unavailable"));
          else job.resolve(event.data.result);
        };
      } catch {
        // Some hosts disable workers. Preserve local search without a server.
        worker = null;
      }
    }
    if (!worker) return runSearch(request);
    return new Promise(function (resolve, reject) {
      pending.set(request.id, {resolve: resolve, reject: reject, request: request});
      worker.postMessage(request);
    });
  }

  // Index fields and search terms are text, including strings that look like HTML.
  function element(tag, className, text) {
    var el = document.createElement(tag);
    if (className) el.className = className;
    if (text) el.textContent = text;
    return el;
  }

  // Match the live reader's literal highlights without parsing any index text as markup.
  function highlighted(className, text, query) {
    var span = element("span", className);
    var phrase = query.trim();
    if (!phrase) {
      span.textContent = text;
      return span;
    }
    var pattern = new RegExp(phrase.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "giu");
    var start = 0;
    for (var match of text.matchAll(pattern)) {
      span.append(text.slice(start, match.index), element("mark", "", match[0]));
      start = match.index + match[0].length;
    }
    span.append(text.slice(start));
    return span;
  }

  // Quote only the passage already chosen for the first public result. Keep
  // ordinary searches, pagination and the public ranking untouched.
  function answerText(hit, terms) {
    if (!hit || !terms) return "";
    const heading = hit.sectionMatch?.section.heading || "";
    const text = hit.passage || "";
    if (text.length < 12) return "";
    const concepts = new Set(terms.values());
    const evidence = new Set();
    for (const word of questionWords(heading + " " + text)) {
      if (terms.has(word)) evidence.add(terms.get(word));
    }
    if (!evidence.size) return "";
    for (const word of questionWords(hit.entry.title)) {
      if (terms.has(word)) evidence.add(terms.get(word));
      if (word === "installation") evidence.add("install");
    }
    if (concepts.size === 1) {
      const term = concepts.values().next().value;
      return new RegExp("\\b" + term + "s? (is|are|lets|provides)\\b", "i").test(text) ? text : "";
    }
    return Array.from(concepts).every(word => evidence.has(word)) ? text : "";
  }

  function renderHits(hits, query, compact, first = true) {
    const terms = first && questionTerms(query.trim().toLowerCase());
    const answer = answerText(hits[0], terms);
    const gap = terms && !answer && element("div", "search-answer-gap", "No verified passage found.");
    if (!hits.length && gap) return gap;
    if (!hits.length) {
      return element("p", compact ? "search-modal__no-results-text" : "search-results-empty__title",
        query ? "No results for “" + query + "”. Try a different keyword." : "No pages in this section.");
    }
    var list = element("ul", compact ? "fura-search-suggest" : "search-page__results-list");
    if (compact) list.setAttribute("role", "presentation");
    if (gap) {
      const notice = element("li");
      notice.append(gap);
      list.append(notice);
    }
    hits.forEach(function (hit, index) {
      var row = element("li", compact ? "search-modal__result" : "search-page__result-item");
      var link = element("a", compact ? "search-modal__result-link" : "search-page__result-link");
      // Legacy indexes can contain absolute production URLs. Keep both
      // navigation and preview under the currently mounted static site.
      const path = pageUrl(hit.entry, hit.sectionMatch);
      link.href = basePath && !path.startsWith(basePath + "/") && path !== basePath
        ? basePath + path : path;
      if (compact) {
        row.setAttribute("role", "presentation");
        link.setAttribute("role", "option");
      }
      var content = element("div", "search-modal__result-content");
      var label = hit.entry.title || "";
      var title = highlighted("search-modal__result-title", label, query);
      // Let long symbols wrap at separators, even inside a highlighted match.
      var walker = document.createTreeWalker(title, NodeFilter.SHOW_TEXT);
      var nodes = [];
      while (walker.nextNode()) nodes.push(walker.currentNode);
      nodes.forEach(function (node) {
        var parts = node.data.split(/(?<=[._/])/);
        if (parts.length > 1) node.replaceWith(...parts.flatMap((part, i) =>
          i ? [document.createElement("wbr"), part] : [part]));
      });
      content.append(title);
      const detail = element("div", "search-modal__result-detail");
      var section = hit.entry.section || "";
      if (compact && section) link.dataset.searchSection = section;
      var badge = section === "api" ? "API" : section.replace(/[-_]/g, " ");
      // Translations often have identical technical titles. Make the destination
      // language visible before the reader follows a cross-language result.
      if (hit.entry.lang) {
        link.hreflang = hit.entry.lang;
        if (hit.entry.lang.toLowerCase() !== document.documentElement.lang.toLowerCase()) {
          badge = [badge, hit.entry.lang.toUpperCase()].filter(Boolean).join(" · ");
        }
      }
      if (badge && badge.toLowerCase() !== label.toLowerCase()) {
        detail.append(element("span", "search-modal__result-badge", badge));
      }
      link.append(content);
      var heading = hit.sectionMatch && hit.sectionMatch.section.heading;
      var distinct = heading && heading.toLowerCase() !== hit.entry.title.toLowerCase();
      if (index === 0 && answer) {
        link.classList.add("search-answer");
        const source = element("span", "search-answer__source");
        source.append(element("span", "", distinct ? label + " · " + heading : label));
        if (hit.entry.edition) source.append(element("small", "", hit.entry.edition));
        link.replaceChildren(element("span", "search-answer__passage", answer), source);
        const sectionLabel = detail.querySelector(".search-modal__result-badge");
        if (sectionLabel) {
          sectionLabel.hidden = true;
          link.append(sectionLabel);
        }
        row.append(link);
        list.append(row);
        return;
      }
      // For a title match, prefer relevant author copy to a raw code or
      // diagram excerpt. Body-only matches still need their passage.
      const needle = query.trim().toLowerCase();
      const description = hit.entry.description || "";
      const described = needle && label.toLowerCase().includes(needle) && description.toLowerCase().includes(needle);
      var snippet = described ? description : hit.snippet || description || heading;
      if (compact && distinct && !snippet.toLowerCase().includes(query.toLowerCase())) snippet = heading;
      if (!compact && distinct && hit.entry.description) snippet = heading + " — " + snippet;
      if (snippet) {
        var limit = compact ? 110 : 155;
        if (snippet.length > limit) snippet = snippet.slice(0, limit).replace(/\s+\S*$/, "") + "…";
        detail.append(highlighted("search-modal__result-snippet", snippet, query));
      }
      if (detail.childNodes.length) link.append(detail);
      row.append(link);
      list.append(row);
    });
    return list;
  }

  function addPagination(panel, list, request, total, appendRows) {
    if (list.children.length >= total) return;
    var more = element("button", request.kind === "page" ? "search-page__more" : "recovery-more", "Show more results");
    more.type = "button";
    more.addEventListener("click", async function () {
      var start = list.children.length;
      more.disabled = true;
      more.textContent = "Loading…";
      try {
        var data = await lookup({...request, offset: start, graph: undefined});
        if (!more.isConnected) return;
        appendRows(data.hits);
        list.children[start]?.querySelector("a").focus();
        if (list.children.length >= data.total) more.remove();
        more.textContent = "Show more results";
      } catch {
        more.textContent = "Try again";
      } finally {
        more.disabled = false;
      }
    });
    panel.append(more);
  }

  function renderSearchPage(panel, data, request) {
    var list = renderHits(data.hits, data.query, false);
    panel.replaceChildren(list);
    panel.dispatchEvent(new Event("fura:search-results", {bubbles: true}));
    addPagination(panel, list, request, data.total, function (hits) {
      list.append(...renderHits(hits, data.query, false, false).children);
      panel.dispatchEvent(new Event("fura:search-results", {bubbles: true}));
    });
  }

  window.FuraStaticSearch = {
    suggest: async function (query, edition, section) {
      var data = await lookup({kind: "suggest", query, filters: {edition, section}});
      return renderHits(data.hits, query, true);
    },
  };

  // Keep all recovery matching on the device. Only indexed headings can contribute a fragment.
  function bindRecovery() {
    var form = document.querySelector("[data-static-recovery]");
    if (!form || form.dataset.bound) return;
    form.dataset.bound = "true";
    var input = form.querySelector('input[name="q"]');
    var panel = document.getElementById("recovery-results");
    var revision = 0;
    var timer;

    var path = location.pathname;
    if (basePath && path.startsWith(basePath + "/")) path = path.slice(basePath.length);
    var parts = path.replace(/\.(?:html?|md)$/i, "").split("/")
      .filter(function (v) { return v && !/^(?:docs|index|404|v\d+(?:\.\d+)*)$/i.test(v); });
    var slug = words(parts.pop() || "");
    var fragment = words(location.hash.slice(1));
    input.value = slug;

    function graph(links, root) {
      if (!links.length) return;
      var aside = element("aside", "recovery-graph");
      var list = element("ul");
      aside.append(element("h2", "", "Connected pages"), element("strong", "", root.title), list);
      for (var [page, relation] of links) {
        var row = element("li");
        var link = element("a", "", page.title);
        link.href = pageUrl(page);
        row.append(element("small", "", relation), link);
        list.append(row);
      }
      aside.id = "recovery-graph";
      aside.tabIndex = -1;
      var jump = element("a", "recovery-jump", "Connected pages ↓");
      jump.href = "#recovery-graph";
      jump.setAttribute("hx-boost", "false");
      panel.querySelector(".recovery-matches h2").after(jump);
      panel.append(aside);
    }

    function result(hit, query) {
      var entry = hit.entry;
      var row = element("li", "recovery-match");
      var link = element("a", "recovery-title", entry.title);
      link.href = pageUrl(entry, hit.sectionMatch);
      var path = pageUrl(entry).split(/[?#]/)[0].slice(basePath.length);
      var trail = path.split("/").filter(Boolean).slice(0, -1)
        .map(function (part) { return part.replace(/[-_]/g, " "); }).join("  /  ");
      if (trail) row.append(element("small", "recovery-trail", trail));
      row.append(link);
      var section = hit.sectionMatch && hit.sectionMatch.section;
      if (section && section.heading && section.heading.toLowerCase() !== entry.title.toLowerCase()) {
        row.append(element("span", "recovery-section", section.heading));
      }
      var text = (hit.snippet || entry.description || "").replace(/\s+/g, " ").trim();
      if (text) {
        var snippet = element("p");
        if (text.length > 190) text = text.slice(0, 187).replace(/\s+\S*$/, "") + "…";
        var pos = text.toLowerCase().indexOf(query);
        if (pos < 0) snippet.textContent = text;
        else snippet.append(text.slice(0, pos), element("mark", "", text.slice(pos, pos + query.length)),
          text.slice(pos + query.length));
        row.append(snippet);
      }
      return row;
    }

    function render(data, request) {
      var query = data.query;
      var needle = query.toLowerCase();
      var hits = data.hits;
      panel.replaceChildren();
      var matches = element("div", "recovery-matches");
      panel.append(matches);
      if (!hits.length) {
        matches.append(element("h2", "", "No results for “" + query + "”"),
          element("p", "", "Try a shorter phrase or use one of the links below."));
        return;
      }
      var list = element("ol", "recovery-list");
      matches.append(element("h2", "", data.total + (data.total === 1 ? " result" : " results")), list);
      function appendRows(rows) {
        for (var hit of rows) list.append(result(hit, needle));
      }
      appendRows(hits);
      addPagination(matches, list, request, data.total, appendRows);
      graph(data.links, hits[0].entry);
    }

    async function search(initial) {
      var id = ++revision;
      var query = input.value.trim();
      panel.replaceChildren();
      if (!query && !(initial && fragment)) return;
      panel.textContent = "Searching…";
      try {
        var request = {kind: "recovery", query: query, slug: slug,
          fragment: initial ? fragment : "", graph: form.dataset.graph};
        var data = await lookup(request);
        if (id !== revision) return;
        if (data.query) {
          input.value = data.query;
          render(data, request);
        }
        else panel.replaceChildren();
      } catch {
        if (id === revision) panel.textContent = "Search is unavailable. Try the links below.";
      }
    }
    input.addEventListener("input", function () {
      revision++;
      clearTimeout(timer);
      timer = setTimeout(function () { search(false); }, 160);
    });
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      clearTimeout(timer);
      search(false);
    });
    search(true);
  }

  bindRecovery();


  var boundSearchForms = new WeakSet();

  function bindSearchPage() {
    var panel = document.getElementById("search-results-panel");
    var input = document.getElementById("search-page-input");
    var form = input && input.closest("form");
    if (!panel || !form || boundSearchForms.has(form)) return;
    boundSearchForms.add(form);
    var filters = document.getElementById("search-workspace-panel");
    var section = document.getElementById("search-page-section");
    var params = new URLSearchParams(window.location.search);
    var globalToggle = document.getElementById("search-page-global");
    input.value = params.get("q") || "";
    if (section) section.value = params.get("section") || "";
    if (globalToggle) globalToggle.checked = params.get("global") === "1";
    form.toggleAttribute("data-filtered", ["mount", "tag", "channel", "edition", "scope"].some(key => params.get(key)));

    // Static pages use the exported index for both search and navigation filters.
    function disablePartialRequests(control) {
      control.setAttribute("hx-disable", "");
      control.setAttribute("hx-boost", "false");
      ["hx-get", "hx-select", "hx-trigger", "hx-target", "hx-push-url"].forEach(function (name) {
        control.removeAttribute(name);
      });
    }
    disablePartialRequests(form);
    var resultCount = document.getElementById("search-page-count");
    var request = 0;
    var links = document.querySelectorAll('a[hx-target="#search-results-panel"], a[data-filter-href]');
    function syncLinks() {
      links.forEach(function (link) {
        if (!link.dataset.filterHref) link.dataset.filterHref = link.href;
        var target = new URL(link.dataset.filterHref);
        if (target.pathname.replace(/\/$/, "") !== basePath + "/search") return;
        disablePartialRequests(link);
        var filter = link.closest(".search-shell-mount-rail") ? "mount" :
          link.closest(".search-shell-scope-rail") ? "section" : target.searchParams.has("tag") ? "tag" : "";
        if (filter) {
          var active = (params.get(filter) || "") === (target.searchParams.get(filter) || "");
          link.classList.toggle("is-active", active);
          if (active) link.setAttribute("aria-current", "true");
          else link.removeAttribute("aria-current");
        }
        if (link.matches(".search-workspace__clear")) return;
        var values = new URLSearchParams(params);
        ["mount", "section", "tag"].forEach(function (key) {
          if (target.searchParams.has(key)) values.set(key, target.searchParams.get(key));
        });
        if (link.closest(".search-shell-scope-rail") && !target.searchParams.has("section")) values.delete("section");
        if (link.closest(".search-shell-mount-rail") && !target.searchParams.has("mount")) values.delete("mount");
        if (target.searchParams.has("q")) values.set("q", target.searchParams.get("q"));
        values.delete("global");
        link.href = basePath + "/search/?" + values;
      });
    }

    async function render() {
      if (!form.isConnected) return;
      var id = ++request;
      var query = input.value.trim();
      if (globalToggle) {
        globalToggle.disabled = !query;
        if (!query) globalToggle.checked = false;
      }
      var global = query && globalToggle && globalToggle.checked;
      var scope = section && section.value;
      for (var [key, value] of [["q", query], ["section", scope], ["global", global && "1"]]) {
        if (value) params.set(key, value);
        else params.delete(key);
      }
      var url = new URL(window.location.href);
      url.search = params.toString();
      history.replaceState(history.state, "", url);
      syncLinks();
      try {
        const edition = params.get("edition") || params.get("channel");
        var options = {kind: "page", query: query, filters: global ? {edition} :
          {section: scope, mount: params.get("mount"), tag: params.get("tag"), edition}};
        panel.setAttribute("aria-busy", "true");
        var data = await lookup(options);
        if (id !== request || !form.isConnected) return;
        renderSearchPage(panel, data, options);
        for (const link of document.querySelectorAll('.search-shell-scope-rail__item')) {
          const count = link.querySelector('.search-shell-scope-rail__count');
          if (!count) continue;
          count.dataset.catalogTotal ??= count.textContent;
          const key = new URL(link.href).searchParams.get('section');
          const value = data.facets ? (key ? data.facets[key] || 0 : data.total)
            : key === scope && !global ? data.total : null;
          count.hidden = !!query && (value === null || !data.total);
          count.textContent = query && value !== null ? value : count.dataset.catalogTotal;
          link.toggleAttribute('data-empty', !!query && value === 0);
        }
        var empty = document.getElementById("static-empty-page");
        if (query && !data.total && empty) panel.prepend(empty.content.cloneNode(true));
        if (resultCount) {
          resultCount.textContent = query ? data.total + (data.total === 1 ? " result" : " results") : "";
        }
        if (filters) {
          var scopeLabel = [params.get("mount"), params.get("tag")].filter(Boolean).join(" / ");
          filters.querySelector(".search-workspace-panel__active")?.remove();
          if (scopeLabel && !global) filters.prepend(element("span", "search-workspace-panel__active", scopeLabel));
        }
      } catch (error) {
        if (id !== request) return;
        if (resultCount) resultCount.textContent = "";
        panel.textContent = "Couldn’t load the search index. Check your connection and try again.";
      } finally {
        if (id === request) {
          panel.inert = false;
          panel.removeAttribute("aria-busy");
        }
      }
    }

    var timer;
    form.querySelector(".search-workspace__clear")?.addEventListener("click", function (event) {
      if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      window.clearTimeout(timer);
      params = new URLSearchParams();
      form.removeAttribute("data-filtered");
      input.value = "";
      if (section) {
        section.value = "";
        section.dispatchEvent(new Event("change", {bubbles:true}));
      }
      render();
    });
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      window.clearTimeout(timer);
      render();
    });
    form.addEventListener("input", function () {
      // A click during the debounce must not open the previous query's link.
      panel.inert = true;
      request++;
      window.clearTimeout(timer);
      timer = window.setTimeout(render, 180);
    });
    syncLinks();
    if (params.toString()) render();
  }

  bindSearchPage();
  document.body.addEventListener("htmx:after:settle", bindSearchPage);
})();
