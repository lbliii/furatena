(function () {
  "use strict";

  if (!window.FURA_STATIC) {
    return;
  }

  var config = window.FURA_STATIC;
  var basePath = config.basePath || "";
  var searchUrl = config.searchUrl || (basePath + "/search.json");
  var indexPromise = null;

  function loadIndex() {
    if (!indexPromise) {
      indexPromise = fetch(searchUrl, {referrerPolicy: "no-referrer"})
        .then(function (response) {
          if (!response.ok) throw new Error("search index unavailable");
          return response.json();
        })
        .catch(function (error) {
          indexPromise = null;
          throw error;
        });
    }
    return indexPromise;
  }

  function tokenize(query) {
    return query
      .toLowerCase()
      .split(/\W+/)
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

  function scoreSection(section, needle, terms) {
    var heading = (section.heading || "").toLowerCase();
    var body = (section.body || "").toLowerCase();
    var score = 0;
    if (needle && heading.indexOf(needle) >= 0) score += 12;
    terms.forEach(function (term) {
      if (heading.indexOf(term) >= 0) score += 8;
      if (body.indexOf(term) >= 0) score += 3;
    });
    return score;
  }

  // A full phrase in one section should beat isolated words in many sections.
  function hasPhrase(text, needle) {
    return /\s/.test(needle) && (text || "").toLowerCase().includes(needle);
  }

  function bestSectionMatch(entry, needle, terms) {
    var best = null;
    (entry.sections || []).forEach(function (section) {
      var score = scoreSection(section, needle, terms);
      var role = namesRole(section, needle);
      if (role) {
        var title = (entry.title || "").toLowerCase();
        var heading = (section.heading || "").toLowerCase();
        var body = (section.body || "").toLowerCase();
        score = 14 + ((" " + needle + " ").includes(" " + heading + " ") ? 12 : 0);
        terms.forEach(function (term) {
          if (!title.includes(term) && body.includes(term)) score += 3;
        });
      }
      var phrase = role || hasPhrase(section.heading, needle) || hasPhrase(section.body, needle);
      if (score > 0 && (!best || (role && !best.role) ||
          (role === best.role && ((phrase && !best.phrase) ||
          (phrase === best.phrase && score > best.score))))) {
        best = { section: section, score: score, phrase: phrase, role: role };
      }
    });
    if (best && !best.phrase && hasPhrase(entry.snippet, needle)) return null;
    return best;
  }

  function scoreEntry(entry, needle, terms) {
    var title = (entry.title || "").toLowerCase();
    var desc = (entry.description || "").toLowerCase();
    var snippet = (entry.snippet || "").toLowerCase();
    var score = 0;
    if (needle && title.indexOf(needle) >= 0) score += 20;
    if ((entry.sections || []).some(function (section) { return namesRole(section, needle); })) score += 14;
    terms.forEach(function (term) {
      if (title.indexOf(term) >= 0) score += 8;
      if (desc.indexOf(term) >= 0) score += 5;
      if (snippet.indexOf(term) >= 0) score += 2;
      (entry.sections || []).forEach(function (section) {
        score += scoreSection(section, needle, [term]);
      });
    });
    return score;
  }

  function resultSnippet(entry, needle, terms, sectionMatch) {
    if (sectionMatch && sectionMatch.section) {
      var heading = sectionMatch.section.heading || "";
      var body = sectionMatch.section.body || "";
      if (hasPhrase(body, needle)) {
        var offset = Math.max(0, body.toLowerCase().indexOf(needle) - 55);
        if (offset) body = "…" + body.slice(offset);
      }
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

  function searchEntries(entries, query, limit) {
    var needle = query.trim().toLowerCase();
    if (!needle) return [];
    var terms = tokenize(needle);
    if (!terms.length) terms = [needle];
    return entries
      .map(function (entry) {
        var sectionMatch = bestSectionMatch(entry, needle, terms);
        return {
          entry: entry,
          phrase: hasPhrase(entry.title, needle) || hasPhrase(entry.snippet, needle) ||
            hasPhrase(entry.description, needle) || Boolean(sectionMatch && sectionMatch.phrase),
          score: scoreEntry(entry, needle, terms),
          snippet: resultSnippet(entry, needle, terms, sectionMatch),
          sectionMatch: sectionMatch,
        };
      })
      .filter(function (hit) {
        return hit.score > 0;
      })
      .sort(function (a, b) {
        return Number(b.phrase) - Number(a.phrase) || b.score - a.score || (a.entry.title || "").localeCompare(b.entry.title || "");
      })
      .slice(0, limit || 12);
  }

  function pageUrl(entry, sectionMatch) {
    var url = new URL(entry.url || "/", window.location.origin);
    if (sectionMatch && sectionMatch.section.anchor) url.hash = sectionMatch.section.anchor;
    return url.pathname + url.search + url.hash;
  }

  // Index fields and search terms are text, including strings that look like HTML.
  function element(tag, className, text) {
    var el = document.createElement(tag);
    if (className) el.className = className;
    if (text) el.textContent = text;
    return el;
  }

  function renderHits(hits, query, compact) {
    if (!hits.length) {
      return element("p", compact ? "search-modal__no-results-text" : "search-results-empty__title",
        query ? "No results for “" + query + "”. Try a different keyword." : "No pages in this section.");
    }
    var list = element("ul", compact ? "fura-search-suggest" : "search-page__results-list");
    if (compact) list.setAttribute("role", "presentation");
    hits.forEach(function (hit) {
      var row = element("li", compact ? "search-modal__result" : "search-page__result-item");
      var link = element("a", compact ? "search-modal__result-link" : "search-page__result-link");
      link.href = pageUrl(hit.entry, hit.sectionMatch);
      if (compact) {
        row.setAttribute("role", "presentation");
        link.setAttribute("role", "option");
      }
      var content = element("div", "search-modal__result-content");
      content.append(element("span", "search-modal__result-title", hit.entry.title));
      if (hit.entry.section) {
        content.append(element("span", "search-modal__result-badge", hit.entry.section === "api" ? "API" : hit.entry.section.replace(/-/g, " ")));
      }
      link.append(content);
      var snippet = compact && hit.sectionMatch ? hit.sectionMatch.section.heading : hit.snippet;
      if (snippet) link.append(element("span", "search-modal__result-snippet", snippet));
      row.append(link);
      list.append(row);
    });
    return list;
  }

  window.FuraStaticSearch = {
    suggest: async function (query) {
      var payload = await loadIndex();
      return renderHits(searchEntries(payload.entries, query, 6), query, true);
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

    function words(value) {
      try {
        value = decodeURIComponent(value);
      } catch {
        return "";
      }
      if (!/^[\p{L}\p{N}._ -]{1,80}$/u.test(value) || /[a-z0-9]{24,}/i.test(value)) return "";
      return value.replace(/[._ -]+/g, " ").trim().toLowerCase();
    }

    var path = location.pathname;
    if (basePath && path.startsWith(basePath + "/")) path = path.slice(basePath.length);
    var parts = path.replace(/\.(?:html?|md)$/i, "").split("/")
      .filter(function (v) { return v && !/^(?:docs|index|404|v\d+(?:\.\d+)*)$/i.test(v); });
    var slug = words(parts.pop() || "");
    var fragment = words(location.hash.slice(1));
    input.value = slug;

    function graphLinks(entries, root) {
      if (!form.dataset.graph) return [];
      var [ids, edges] = JSON.parse(form.dataset.graph);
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
      return Array.from(seen).slice(0, 6);
    }

    function graph(entries, root) {
      var links = graphLinks(entries, root);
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
      var text = (entry.description || hit.snippet || entry.snippet || "").replace(/\s+/g, " ").trim();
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

    function render(entries, query, heading) {
      var needle = query.toLowerCase();
      var hits = searchEntries(entries, query, entries.length);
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
      hits = anchors.concat(exact, Array.from(ranked.values()));
      panel.replaceChildren();
      var matches = element("div", "recovery-matches");
      panel.append(matches);
      if (!hits.length) {
        matches.append(element("h2", "", "No results for “" + query + "”"),
          element("p", "", "Try a shorter phrase or use one of the links below."));
        return;
      }
      var list = element("ol", "recovery-list");
      matches.append(element("h2", "", hits.length + (hits.length === 1 ? " result" : " results")), list);
      var shown = 0;
      var more = element("button", "recovery-more", "Show more results");
      more.type = "button";
      function next() {
        var start = shown;
        for (var hit of hits.slice(start, start + 6)) {
          list.append(result(hit, needle));
          shown++;
        }
        if (start) list.children[start].querySelector("a").focus();
        if (shown === hits.length) more.remove();
      }
      matches.append(more);
      more.addEventListener("click", next);
      next();
      graph(entries, hits[0].entry);
    }

    async function search(initial) {
      var id = ++revision;
      var query = input.value.trim();
      panel.replaceChildren();
      if (!query && !(initial && fragment)) return;
      panel.textContent = "Searching…";
      try {
        var entries = (await loadIndex()).entries;
        if (id !== revision) return;
        var heading = initial && fragment && entries.some(function (entry) {
          return (entry.sections || []).some(function (section) {
            return words(section.anchor || "") === fragment;
          });
        });
        if (heading) query = input.value = fragment;
        if (query) render(entries, query, heading ? fragment : "");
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


  function bindSearchPage() {
    var panel = document.getElementById("search-results-panel");
    var input = document.getElementById("search-page-input");
    var form = input && input.closest("form");
    if (!panel || !form || form.dataset.chirpStaticSearchBound) return;
    form.dataset.chirpStaticSearchBound = "1";
    var filters = document.getElementById("search-workspace-panel");
    var section = document.getElementById("search-page-section");
    var params = new URLSearchParams(window.location.search);
    var globalToggle = document.getElementById("search-page-global");
    input.value = params.get("q") || "";
    if (section) section.value = params.get("section") || "";
    if (globalToggle) globalToggle.checked = params.get("global") === "1";

    // Static pages use the exported index for both search and navigation filters.
    function disablePartialRequests(control) {
      control.setAttribute("hx-disable", "");
      control.setAttribute("hx-boost", "false");
      ["hx-get", "hx-select", "hx-trigger", "hx-target", "hx-push-url"].forEach(function (name) {
        control.removeAttribute(name);
      });
    }
    disablePartialRequests(form);
    var topics = filters && filters.querySelector(".search-workspace-panel__topics");
    var request = 0;
    var links = document.querySelectorAll('a[hx-target="#search-results-panel"]');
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
        if (link.matches(".search-workspace-panel__reset")) return;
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
      var id = ++request;
      var query = input.value.trim();
      if (globalToggle) globalToggle.disabled = !query;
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
        var payload = await loadIndex();
        if (id !== request) return;
        var entries = payload.entries.filter(function (entry) {
          return global || ((!scope || (entry.section || "Documentation") === scope) &&
            (!params.has("mount") || entry.mount === params.get("mount")) &&
            (!params.has("tag") || (entry.tags || []).includes(params.get("tag"))));
        });
        var hits = query ? searchEntries(entries, query, entries.length)
          : entries.map(function (entry) { return {entry: entry, snippet: entry.description}; });
        panel.replaceChildren(renderHits(hits, query, false));
        var empty = document.getElementById("static-empty-page");
        if (query && !hits.length && empty) panel.prepend(empty.content.cloneNode(true));
        if (filters) {
          var count = element("strong", "", hits.length + (hits.length === 1 ? " result" : " results"));
          var reset = element("a", "search-workspace-panel__reset", "Reset");
          reset.href = basePath + "/search/";
          var summary = element("div", "search-workspace-panel__summary");
          summary.append(count, reset);
          var scopeLabel = [params.get("mount"), params.get("tag")].filter(Boolean).join(" / ");
          if (scopeLabel && !global) summary.append(element("span", "search-workspace-panel__active", scopeLabel));
          if (topics) summary.append(topics);
          filters.replaceChildren(summary);
        }
      } catch (error) {
        if (id === request) panel.textContent = "Couldn’t load the search index. Check your connection and try again.";
      }
    }

    var timer;
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      window.clearTimeout(timer);
      render();
    });
    form.addEventListener("input", function () {
      window.clearTimeout(timer);
      timer = window.setTimeout(render, 180);
    });
    syncLinks();
    if (params.toString()) render();
  }

  bindSearchPage();
  document.body.addEventListener("htmx:afterSettle", bindSearchPage);
  document.body.addEventListener("htmx:after:settle", bindSearchPage);
})();
