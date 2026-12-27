(() => {
  if (!window.customElements || customElements.get("fura-doc-tabs")) return;
  let nextGroup = 0;

  class DocsTabs extends HTMLElement {
    connectedCallback() {
      if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", () => this.initialize(), { once: true });
      } else {
        this.initialize();
      }
    }

    initialize() {
      if (this.tabs || !this.isConnected) return;
      const list = this.querySelector(":scope > [data-tab-controls]");
      const panels = [...this.querySelectorAll(":scope > .fura-tab-panels > .fura-tab-panel")];
      if (!list) return;
      const tabs = [...list.querySelectorAll(":scope > button[data-tab-key]")];
      if (!tabs.length || tabs.length !== panels.length) return;
      this.tabs = tabs;
      this.panels = panels;
      list.setAttribute("role", "tablist");
      const group = ++nextGroup;
      tabs.forEach((tab, i) => {
        tab.id = "fura-tab-" + group + "-" + i;
        panels[i].id = tab.id + "-panel";
        tab.setAttribute("role", "tab");
        tab.setAttribute("aria-controls", panels[i].id);
        panels[i].setAttribute("role", "tabpanel");
        panels[i].setAttribute("aria-labelledby", tab.id);
        panels[i].tabIndex = 0;
        const label = panels[i].querySelector(":scope > .fura-tab-panel__label");
        if (label) label.hidden = true;
        // File names and custom tab labels still need the language below them.
        if (this.classList.contains("chirp-theme-directive-tabs--code")) {
          const language = panels[i].querySelector(".code-language")?.textContent.trim().toLowerCase();
          const name = tab.textContent.trim().toLowerCase();
          if (language === name || (language === "js" && name === "javascript") ||
              (language === "py" && name === "python")) panels[i].dataset.languageTab = "";
        }
      });

      const sync = this.dataset.sync;
      this.storageKey = sync && sync.toLowerCase() !== "none" ? "fura-tabs-sync-" + sync : null;
      let index = tabs.findIndex(tab => tab.dataset.tabKey === this.dataset.initial);
      if (this.storageKey) {
        try {
          const stored = localStorage.getItem(this.storageKey);
          if (stored !== null) {
            const saved = /^\d+$/.test(stored) ? Number(stored) : tabs.findIndex(tab => tab.dataset.tabKey === stored);
            if (tabs[saved] && !tabs[saved].disabled) index = saved;
          }
        } catch { /* Storage is optional in private and sandboxed frames. */ }
      }
      if (!tabs[index] || tabs[index].disabled) index = tabs.findIndex(tab => !tab.disabled);
      if (index < 0) return;
      this.select(index);
      // Named code choices survive a different order in the next example.
      // Custom groups and :sync: none retain the author's behavior.
      if (sync === "language" && this.classList.contains("chirp-theme-directive-tabs--code")) {
        const names = new Map([["python", "python"], ["py", "python"], ["javascript", "js"], ["js", "js"], ["curl", "curl"]]);
        this.languages = tabs.map(tab => names.get(tab.textContent.trim().toLowerCase()));
        this.selectLanguage(window.FuraDocs?.examples?.language);
      }
      list.hidden = false;
      list.addEventListener("click", event => {
        const i = tabs.indexOf(event.target.closest("button"));
        if (i >= 0 && !tabs[i].disabled) this.activate(i);
      });
      list.addEventListener("keydown", event => {
        const enabled = tabs.filter(tab => !tab.disabled);
        const current = enabled.indexOf(event.target);
        if (current < 0) return;
        let next;
        switch (event.key) {
          case "ArrowLeft": next = (current + enabled.length - 1) % enabled.length; break;
          case "ArrowRight": next = (current + 1) % enabled.length; break;
          case "Home": next = 0; break;
          case "End": next = enabled.length - 1; break;
          default: return;
        }
        event.preventDefault();
        this.activate(tabs.indexOf(enabled[next]));
        enabled[next].focus();
      });
    }

    select(index) {
      if (!this.tabs || !this.tabs[index] || this.tabs[index].disabled) return;
      this.tabs.forEach((tab, i) => {
        tab.setAttribute("aria-selected", String(i === index));
        tab.tabIndex = i === index ? 0 : -1;
        this.panels[i].hidden = i !== index;
      });
      // A saved language may be beyond a phone's clipped tab strip. Reveal
      // it inside the strip without moving the reader to this example.
      const active = this.tabs[index];
      const list = active.parentElement;
      if (list.scrollWidth > list.clientWidth) {
        const range = list.getBoundingClientRect();
        const tab = active.getBoundingClientRect();
        if (tab.left < range.left) list.scrollLeft += tab.left - range.left;
        else if (tab.right > range.right) list.scrollLeft += tab.right - range.right;
      }
    }

    selectLanguage(language) {
      if (language && this.languages?.includes(language)) this.select(this.languages.indexOf(language));
    }

    activate(index) {
      this.select(index);
      if (!this.storageKey) return;
      if (this.languages?.[index] && window.FuraDocs?.examples) {
        window.FuraDocs.examples.selectLanguage(this.languages[index]);
        return;
      }
      document.querySelectorAll("fura-doc-tabs[data-sync]").forEach(other => {
        if (other !== this && other.tabs && other.dataset.sync === this.dataset.sync) other.select(index);
      });
      try { localStorage.setItem(this.storageKey, String(index)); }
      catch { /* In-page synchronization still works without storage. */ }
    }
  }
  customElements.define("fura-doc-tabs", DocsTabs);
})();
