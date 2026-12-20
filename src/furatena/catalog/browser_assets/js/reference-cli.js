/* Progressively enhance the generated article. The tables remain the print and no-JS reference. */
(function () {
  'use strict';

  const scope = '[data-reference-layout="cli"] .docs-content';
  const builders = new WeakMap();
  const tasks = {
    'Build & publish': ['build', 'serve', 'check', 'pdf', 'pmd', 'init', 'stop', 'publish-shard'],
    'Write & maintain': ['author', 'content', 'migrate', 'theme'],
    'Inspect & validate': ['docs-reference', 'docs-inventory', 'docs-quality', 'query', 'impact', 'api-diff', 'agent-diff', 'evals', 'scorecard'],
    'Operate & integrate': ['promotion', 'activation', 'mcp', 'recipes', 'upgrade'],
  };

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = 'fura-cli-' + className;
    if (text) node.textContent = text;
    return node;
  }

  function link(id, text) {
    const anchor = element('a', '', text);
    anchor.href = '#' + id;
    return anchor;
  }

  function button(text, onClick) {
    const control = element('button', '', text);
    control.type = 'button';
    control.addEventListener('click', onClick);
    return control;
  }

  function readCommands(start) {
    const commands = [];
    for (let heading = start.nextElementSibling; heading; heading = heading.nextElementSibling) {
      if (heading.matches('h2')) break;
      if (!heading.matches('h3[id]')) continue;
      const name = heading.querySelector(':scope > code')?.textContent.trim();
      const description = heading.nextElementSibling;
      const table = description?.nextElementSibling;
      if (!name || !/^[\w-]+(?: [\w-]+)*$/.test(name) || !description?.matches('p') || !table?.matches('table') ||
          table.tHead?.rows[0]?.cells[0]?.textContent.trim() !== 'Argument or option') return [];
      const options = [];
      for (const row of table.querySelectorAll('tbody tr')) {
        if (row.cells.length !== 6) return [];
        const [label, required, initial, , type, help] = Array.from(row.cells, cell =>
          cell.textContent.trim() === '—' ? '' : cell.textContent.trim()
        );
        const choices = Array.from(row.cells[3].querySelectorAll('code'), code => code.textContent);
        const key = label.split(', ').at(-1);
        if (!/^[\w-]+$/.test(key)) return [];
        const id = heading.id + '-' + key.replace(/^-+/, '');
        options.push({ id, key, label, required: required === 'yes', initial, choices, type, help });
      }
      const verb = name.split(' ')[1];
      const group = Object.keys(tasks).find(task => tasks[task].includes(verb)) || 'Other commands';
      commands.push({
        id: heading.id, name, group, options, summary: description.textContent.trim(),
        source: [heading, description, table],
      });
    }
    return commands;
  }

  function navigatorFor(commands, sections) {
    const nav = element('nav', 'nav');
    nav.setAttribute('aria-label', 'Commands');
    const search = element('input');
    search.type = 'search';
    search.placeholder = 'Find a command or flag';
    search.setAttribute('aria-label', search.placeholder);
    search.autocomplete = 'off';
    search.spellcheck = false;
    const results = element('div', 'results');
    const status = element('span', 'status');
    status.setAttribute('role', 'status');
    const root = commands[0].name.split(' ')[0];
    const shared = commands.every(item => item.name.split(' ')[0] === root);
    nav.append(element('strong', 'label', shared ? root : 'Command line'), search, status, results);
    // A large command set starts with one working group. Preserve the
    // reader's own disclosure choices when navigating between commands.
    const dense = commands.length > 30;
    const closed = new Set(dense ? commands.map(item => item.group) : []);
    const names = new Set(commands.filter(item => !item.options.length).map(item => item.name));

    function render(active) {
      const query = search.value.trim().toLowerCase();
      const words = query.split(/\s+/);
      // An exact command outranks another command with a similarly named flag.
      const direct = command => command.name.toLowerCase().endsWith(' ' + query);
      const ordered = query ? commands.slice().sort((a, b) => Number(direct(b)) - Number(direct(a))) : commands;
      results.replaceChildren();
      let count = 0;
      for (const group of [...Object.keys(tasks), 'Other commands']) {
        const branch = element('details', 'group');
        const label = element('summary', '', group);
        branch.append(label);
        for (const command of ordered) {
          if (command.group !== group) continue;
          const name = command.name.toLowerCase();
          const matched = words.every(word => name.includes(word));
          const flags = matched ? [] : command.options.filter(option => {
            const text = name + ' ' + option.label.toLowerCase();
            return words.every(word => text.includes(word));
          });
          if (!matched && !flags.length) continue;
          count++;
          const short = shared && !query && command.name !== root ? command.name.slice(root.length + 1) : command.name;
          const anchor = link(command.id, short);
          anchor.setAttribute('aria-label', command.name);
          if (short.includes(' ') && !query && shared) {
            const parent = command.name.slice(0, command.name.lastIndexOf(' '));
            // Parent commands list their children in the editor. In a long
            // rail expose only the branch containing the selected command.
            if (dense && names.has(parent) && !active?.name.startsWith(parent + ' ')) continue;
            anchor.className = 'fura-cli-subcommand';
            if (names.has(parent)) anchor.textContent = command.name.slice(parent.length + 1);
          }
          anchor.title = command.summary;
          if (active === command) anchor.setAttribute('aria-current', 'true');
          if (flags.length) {
            branch.append(element('span', '', command.name));
            for (const flag of flags) branch.append(link(flag.id, flag.label));
          } else {
            branch.append(anchor);
          }
        }
        if (branch.childElementCount > 1) {
          const initiallyOpen = !!query || !closed.has(group) || active?.group === group;
          branch.open = initiallyOpen;
          let open = initiallyOpen;
          branch.addEventListener('toggle', () => {
            if (query || !branch.isConnected || open === branch.open) return;
            open = branch.open;
            if (branch.open) closed.delete(group);
            else closed.add(group);
          });
          const size = query ? branch.querySelectorAll('a').length : commands.filter(item => item.group === group).length;
          label.append(element('small', '', String(size)));
          results.append(branch);
        }
      }
      status.textContent = !count ? 'No matches' : query ? count + ' of ' + commands.length + ' commands' : '';
      if (!query) {
        results.append(element('strong', '', 'Reference'));
        for (const section of sections) results.append(link(section.id, section.textContent.trim()));
      }
    }
    search.addEventListener('input', () => render(current));
    search.addEventListener('keydown', event => {
      if (event.isComposing) return;
      if (event.key === 'Enter') {
        event.preventDefault();
        results.querySelector('details[open] a, :scope > a')?.click();
      } else if (event.key === 'Escape') {
        search.value = '';
        render(current);
      }
    });
    let current;
    return {
      nav,
      select(command) {
        current = command;
        render(command);
        const target = results.querySelector('[aria-current]');
        if (target) {
          const y = target.getBoundingClientRect().top - results.getBoundingClientRect().top;
          if (y < 0 || y + target.offsetHeight > results.clientHeight) results.scrollTop += y - results.clientHeight / 3;
        }
      },
    };
  }

  // Single quotes in a POSIX shell argument must be escaped outside the quotes.
  function quote(value) {
    return /^[A-Za-z0-9_./-]+$/.test(value) ? value : "'" + value.replaceAll("'", "'\\''") + "'";
  }

  function optionRow(option) {
    const { id, label, type, choices, initial, required, help } = option;
    const row = element('div', 'option');
    row.id = id;
    const field = element(choices.length ? 'select' : 'input');
    field.id = id + '-input';
    field.required = required;
    if (choices.length) {
      field.add(new Option(initial || 'Choose…', ''));
      for (const choice of choices) field.add(new Option(choice, choice));
    } else {
      field.type = type === 'bool' ? 'checkbox' : ['float', 'int'].includes(type) ? 'number' : 'text';
      if (type === 'float') field.step = 'any';
      field.placeholder = initial || (required ? 'Required' : 'Optional');
      field.autocomplete = 'off';
      field.spellcheck = false;
    }
    const copy = element('div');
    const title = element('label');
    title.htmlFor = field.id;
    title.append(element('code', '', label));
    const target = link(id, '#');
    target.setAttribute('aria-label', 'Link to ' + label);
    const detail = element('small', '', [type, required ? 'required' : ''].filter(Boolean).join(' · '));
    copy.append(title, detail, target);
    if (help) {
      const hint = element('span', 'help', help);
      hint.id = id + '-help';
      field.setAttribute('aria-describedby', hint.id);
      copy.append(hint);
    }
    row.append(copy, field);
    return { ...option, field, row };
  }

  function commandExamples(command) {
    if (command.name === 'fura serve') {
      return {
        Configured: {},
        Preview: { '--preview': true },
        'Alternate port': { '--host': '127.0.0.1', '--port': '8080' },
      };
    }
    if (command.name !== 'fura build') return {};
    const prefix = window.FURA_STATIC?.basePath || '/manual';
    return {
      'GitHub Pages': { output: './public', '--base-path': prefix, '--full': true },
      'Domain root': { output: './public', '--base-path': '/', '--full': true },
      Incremental: { output: './public', '--base-path': prefix, '--incremental': true },
    };
  }

  function editorFor(command, commands) {
    const article = element('section', 'editor');
    const title = element('h3', 'title');
    title.tabIndex = -1;
    const permalink = link(command.id, command.name);
    title.append(permalink);
    article.append(title,
      element('p', 'intro', command.summary));

    const examples = commandExamples(command);
    const presets = element('div', 'presets');
    for (const name of Object.keys(examples)) presets.append(button(name, () => reset(name)));
    const terminal = element('div', 'terminal');
    const bar = element('div', 'bar');
    const line = element('samp', 'line');
    const note = element('div', 'note');
    const feedback = element('span');
    feedback.setAttribute('role', 'status');
    const copy = button('Copy command', async () => {
      try {
        await window.FuraDocsUtils.copyToClipboard(line.textContent);
        feedback.textContent = 'Copied';
      } catch {
        feedback.textContent = 'Select the command to copy manually';
      }
    });
    bar.append(element('span', '', '›_  Shell preview'), feedback, copy);
    terminal.append(bar, line, note);
    const tools = element('aside', 'tools');
    tools.setAttribute('aria-label', 'Command preview');
    tools.append(terminal);
    const address = element('div', 'address');
    if (command.name === 'fura serve') tools.append(address);
    if (presets.childElementCount) {
      presets.setAttribute('role', 'group');
      presets.setAttribute('aria-label', 'Command examples');
      for (const preset of presets.children) {
        const name = preset.textContent;
        const args = examples[name];
        const tokens = [command.name];
        for (const { key } of command.options) {
          if (!Object.hasOwn(args, key)) continue;
          if (key.startsWith('-')) tokens.push(key);
          if (args[key] !== true) tokens.push(quote(args[key]));
        }
        preset.dataset.example = name;
        preset.setAttribute('aria-label', name);
        preset.append(element('code', '', tokens.join(' ')));
      }
      tools.append(presets);
    }

    const fields = command.options.map(optionRow);
    const byKey = new Map(fields.map(item => [item.key, item.field]));
    // Without --preview, serve runs in author mode.
    const modes = new Set(['--preview']);
    const modeFields = command.name === 'fura serve' ? fields.filter(item => modes.has(item.key)) : [];
    const defaultMode = element('input');
    if (modeFields.length) {
      defaultMode.type = 'radio';
      defaultMode.name = command.id + '-mode';
      defaultMode.autocomplete = 'off';
      for (const { field } of modeFields) {
        field.type = 'radio';
        field.name = defaultMode.name;
      }
    }
    const children = commands.filter(item => item.name.startsWith(command.name + ' '));
    const main = ['output', '--base-path', '--full', '--incremental', '--json'];
    const details = element('details', 'details');
    details.append(element('summary', '', 'More options'));
    if (fields.length) {
      const heading = element('div', 'heading');
      heading.append(element('strong', '', modeFields.length ? 'Serving mode' : 'Options'), button('Reset example', () => reset(active)));
      article.append(heading);
      if (fields.length >= 10 && !presets.childElementCount && !modeFields.length) {
        const filter = element('input', 'filter');
        filter.type = 'search';
        filter.placeholder = 'Filter flags';
        filter.setAttribute('aria-label', filter.placeholder);
        const count = element('small');
        count.setAttribute('role', 'status');
        const refresh = () => {
          const terms = filter.value.trim().toLowerCase().split(/\s+/);
          let matches = 0;
          for (const item of fields) {
            const text = [item.label, item.type, item.help].join(' ').toLowerCase();
            item.row.hidden = !terms.every(term => text.includes(term));
            if (!item.row.hidden) matches++;
          }
          count.textContent = matches === fields.length ? fields.length : matches + ' / ' + fields.length;
        };
        filter.addEventListener('input', refresh);
        filter.addEventListener('keydown', event => {
          if (event.key === 'Enter' && !event.isComposing) {
            event.preventDefault();
            fields.find(item => !item.row.hidden)?.field.focus();
          }
        });
        heading.firstChild.append(count);
        article.append(filter);
        refresh();
      }
      if (command.name === 'fura build') {
        for (const key of main) {
          const item = fields.find(option => option.key === key);
          if (item) article.append(item.row);
        }
        for (const item of fields) if (!main.includes(item.key)) details.append(item.row);
        if (details.childElementCount > 1) article.append(details);
      } else if (modeFields.length) {
        const group = element('fieldset', 'modes');
        group.setAttribute('aria-label', 'Serving mode');
        const label = element('label', 'option', 'Use configured mode');
        label.append(defaultMode);
        group.append(label, ...modeFields.map(mode => mode.row));
        const server = element('div', 'server');
        for (const item of fields) {
          if (modeFields.includes(item)) continue;
          if (item.key === '--host' || item.key === '--port') {
            item.field.placeholder = item.help.match(/\(default ([^)]+)\)/)?.[1] || item.field.placeholder;
            server.append(item.row);
          } else if (item.key !== '--json') {
            details.append(item.row);
          }
        }
        article.append(group, element('strong', 'heading', 'Server'), server);
        if (byKey.has('--json')) article.append(byKey.get('--json').closest('.fura-cli-option'));
        if (details.childElementCount > 1) article.append(details);
      } else {
        for (const item of fields) article.append(item.row);
      }
    }
    const help = element('div', 'help-command', 'Terminal help ');
    help.append(element('code', '', command.name + ' --help'));
    if (!children.length) tools.append(help);
    const related = commands.filter(other => other !== command && other.group === command.group &&
      other.name.split(' ').length === 2);
    if (related.length && !children.length && command.group !== 'Other commands') {
      const links = element('nav', 'related');
      links.setAttribute('aria-label', 'Related commands');
      links.append(element('strong', '', 'Related commands'));
      for (const other of related.slice(0, 3)) {
        const anchor = link(other.id, other.name);
        anchor.append(element('small', '', other.summary));
        links.append(anchor);
      }
      tools.append(links);
    }
    if (children.length && !fields.length) {
      const choices = element('nav', 'children');
      choices.setAttribute('aria-label', command.name + ' subcommands');
      for (const child of children) {
        const anchor = link(child.id, '');
        anchor.setAttribute('aria-label', child.name);
        anchor.append(element('code', '', child.name.slice(command.name.length + 1)),
          element('small', '', child.summary));
        choices.append(anchor);
      }
      article.append(choices);
    }

    const settings = element('div', 'settings');
    settings.append(...article.childNodes);
    article.append(settings, tools);

    function update(selected) {
      for (const preset of presets.children) {
        preset.setAttribute('aria-pressed', String(preset.dataset.example === selected));
      }
      feedback.textContent = '';
      const parts = [element('span', '', command.name)];
      const positionals = [];
      const missing = [];
      for (const { key, field } of fields) {
        if (!field.validity.valid) missing.push(key);
        if (field.type === 'checkbox' || field.type === 'radio') {
          if (field.checked) parts.push(' ', element('b', '', key));
        } else if (field.value) {
          if (key.startsWith('-')) {
            parts.push(' ', element('b', '', key), field.value.startsWith('-') ? '=' : ' ', quote(field.value));
          } else {
            positionals.push(field.value);
          }
        }
      }
      if (positionals.some(value => value.startsWith('-'))) {
        parts.push(' --', ...positionals.map(value => ' ' + quote(value)));
      } else {
        parts.splice(1, 0, ...positionals.map(value => ' ' + quote(value)));
      }
      if (children.length && !byKey.get('--version')?.checked) parts.push(' --help');
      line.replaceChildren(...parts);
      copy.disabled = !!missing.length;
      if (command.name === 'fura serve') {
        const host = byKey.get('--host')?.value || '127.0.0.1';
        const port = byKey.get('--port')?.value || '8001';
        const selectedMode = modeFields.find(item => item.field.checked);
        address.replaceChildren(element('strong', '', 'Bind address'),
          element('code', '', host + ':' + port),
          element('small', '', selectedMode?.help || 'Use the configured serving mode.'));
      }
      if (missing.length) {
        note.textContent = 'Complete ' + missing.join(', ') + ' to copy.';
      } else if (command.name === 'fura build') {
        note.textContent = 'Output → ' + (byKey.get('output')?.value || 'Default public directory') +
          '  ·  URL prefix → ' + (byKey.get('--base-path')?.value || 'Derived from site URL');
      } else {
        note.textContent = '';
      }
    }

    let active;
    function reset(name) {
      active = name;
      const values = examples[name] || {};
      for (const { key, field } of fields) {
        if (field.type === 'checkbox' || field.type === 'radio') field.checked = !!values[key];
        else field.value = values[key] || '';
      }
      if (modeFields.length) defaultMode.checked = !modeFields.some(item => item.field.checked);
      update(name);
    }
    article.addEventListener('input', event => {
      if (command.name === 'fura build' && event.target.checked) {
        const full = byKey.get('--full');
        const incremental = byKey.get('--incremental');
        if (full && incremental && (event.target === full || event.target === incremental)) {
          (event.target === full ? incremental : full).checked = false;
        }
      }
      update();
    });
    reset(Object.keys(examples)[0]);
    return article;
  }

  function enhance(content) {
    if (builders.has(content) || !content.isConnected) return;
    const start = content.querySelector(':scope > h2#cli-commands-and-options');
    if (!start) return;
    // A serialized history snapshot has markup but no event listeners.
    content.querySelector(':scope > .fura-cli')?.remove();
    const commands = readCommands(start);
    if (!commands.length) return;
    const sections = content.querySelectorAll(':scope > #cli-commands-and-options ~ h2[id]');
    const navigation = navigatorFor(commands, sections);
    const frame = element('div');
    frame.className = 'fura-cli';
    if (window.htmx?.version?.startsWith('2.')) frame.setAttribute('hx-history', 'false');
    frame.append(navigation.nav);
    let active;
    function show(initial = false) {
      const id = location.hash.slice(1);
      const match = commands.find(item => item.id === id || item.options.some(option => option.id === id));
      const command = match || (id && active) || commands.find(item => item.name === 'fura build') || commands[0];
      if (active !== command) {
        frame.replaceChildren(navigation.nav, editorFor(command, commands));
        navigation.select(command);
        active = command;
      }
      if (!match) return;
      const field = document.getElementById(id + '-input');
      const details = field?.closest('details');
      if (details) details.open = true;
      const target = field || frame.querySelector('.fura-cli-title');
      if (field || !initial) target.focus({ preventScroll: true });
      if (field) {
        const filter = frame.querySelector('.fura-cli-filter');
        if (filter && field.closest('[hidden]')) {
          filter.value = '';
          filter.dispatchEvent(new Event('input'));
          field.focus({preventScroll: true});
        }
        field.closest('.fura-cli-option').scrollIntoView({block: 'center'});
      } else if (target.getBoundingClientRect().top < 72 || target.getBoundingClientRect().bottom > innerHeight) {
        target.scrollIntoView({block: 'start'});
      }
    }
    frame.addEventListener('click', event => {
      const anchor = event.target.closest('a');
      if (anchor && anchor.hash === location.hash && !event.metaKey && !event.ctrlKey) show();
    });
    builders.set(content, show);
    const generation = start.previousElementSibling;
    start.after(frame);
    if (generation?.matches('details')) frame.after(generation);
    content.querySelector(':scope > .fura-jump')?.remove();
    for (const command of commands) {
      for (const node of command.source) node.classList.add('fura-cli-source');
    }
    show(true);
  }

  window.addEventListener('hashchange', () => {
    document.querySelectorAll(scope).forEach(content => builders.get(content)?.());
  });
  window.FuraDocs?.enhance?.register('reference-cli', {
    enhance(root) { root.querySelectorAll(scope).forEach(enhance); },
  });
})();
