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
      indexPromise = fetch(searchUrl)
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
    el.className = className;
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
        if (filters) {
          var count = element("strong", "", hits.length + (hits.length === 1 ? " result" : " results"));
          var reset = element("a", "search-workspace-panel__reset", "Reset");
          reset.href = basePath + "/search/";
          var summary = element("div", "lagoon-static-summary");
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
