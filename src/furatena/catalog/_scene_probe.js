(root, sample) => {
  const clock = PlumeMotion.getTimeline(root);
  const name = root.dataset.plumeTimeline;
  const all = (track) =>
    [...root.querySelectorAll('[data-plume-track="' + track + '"]')].filter(
      (el) => el.closest("[data-plume-timeline]") === root,
    );
  const cue = root.querySelector("[data-fura-cue]:checked,[data-fura-cue][aria-pressed=true]");
  const visible = (el) =>
    el?.getClientRects().length &&
    el.checkVisibility({ opacityProperty: true, visibilityProperty: true });
  const near = (a, b) => Math.abs(a - b) < 0.02;
  const require = (ok, reason) => {
    if (!ok) throw new Error(reason);
  };
  const read = (track, index = 0) => {
    const el = all(track)[index];
    require(el, "missing " + track);
    const s = getComputedStyle(el),
      rect = el.getBoundingClientRect();
    const m = new DOMMatrixReadOnly(s.transform === "none" ? undefined : s.transform);
    return {
      h: rect.height,
      dy: m.m42,
      alpha: +s.opacity,
      scale: m.m22,
      dash: parseFloat(s.strokeDashoffset),
      clip: parseFloat(s.clipPath.match(/([.0-9]+)%/)?.[1]),
    };
  };
  // Keep the expected geometry independent of the recipe keyframes.
  const checks = {
    "fura-relay"(p) {
      const packet = all("packet")[0],
        stops = all("hop");
      require(visible(packet) && stops.length === 3, "missing packet or stops");
      const center = (el) => {
        const box = el.getBoundingClientRect();
        return box.x + box.width / 2;
      };
      const svg = packet.ownerSVGElement;
      const x = p < 0.4 ? 60 + 550 * p : p <= 0.6 ? 280 : 280 + 550 * (p - 0.6);
      const expected = new DOMPoint(x, 44).matrixTransform(svg.getScreenCTM());
      const stage = p < 0.4 ? "0" : p <= 0.6 ? "0.5" : "1";
      require(Math.abs(center(packet) - expected.x) < 2, "packet off path at " + p);
      const note = root.querySelector("[data-fura-note]:not([hidden])");
      require(visible(note) &&
        note.dataset.furaNote === stage &&
        root.querySelector("[data-fura-stop][aria-pressed=true]")?.dataset.furaStop ===
          stage, "packet, caption and selected stop disagree");
    },
    "fura-fit"(p) {
      const lid = read("lid"),
        insert = read("insert");
      if (!p) require(near(lid.dy, 0) && near(insert.dy, 0), "assembly starts closed");
      if (p === 0.25) require(insert.dy > 1 && near(lid.dy, 0), "insert must precede lid");
      if (p === 1)
        require(lid.dy > insert.dy &&
          insert.dy > 1 &&
          read("guide").alpha < 0.01, "layers did not seat or guides stayed visible");
    },
    "fura-fold"(p) {
      const paper = read("leaf"),
        imprint = read("imprint");
      if (!p) require(paper.scale < 0.95 && imprint.alpha < 0.3, "sheet starts flat");
      if (p === 0.25) require(paper.alpha > 0.5 && imprint.alpha < 0.3, "imprint leads sheet");
      if (p === 1) {
        require(near(paper.scale, 1) && near(imprint.alpha, 1), "sheet did not open");
        const leaf = all("leaf")[0];
        if (leaf.id === "booktext")
          require(cue &&
            visible(leaf.children[cue.value]) &&
            [...leaf.children].filter(visible).length === 1, "selected representation missing");
      }
    },
    "fura-press"(p) {
      const plate = read("print");
      if (!p) require(plate.clip > 95, "ink starts exposed");
      if (p === 0.25)
        require(plate.clip > 0 &&
          plate.clip < 95 &&
          read("caption").alpha < 0.5, "ink and caption order");
      if (p === 1) {
        const image = all("print")[0].children[cue.value];
        require(near(plate.clip, 0) &&
          visible(image) &&
          image.naturalWidth &&
          visible(all("caption")[0].children[cue.value]), "ink, image and caption disagree");
      }
    },
    "fura-edition"(p) {
      const lines = all("line");
      require(lines.length === 3 && lines.every((el) => el.textContent.trim()), "missing headline");
      if (p === 0.25)
        require(read("line", 0).alpha > read("line", 1).alpha &&
          read("line", 1).alpha > read("line", 2).alpha, "line stagger order");
      if (p === 1)
        require(lines.every(visible) &&
          root.querySelector("h2 span").textContent.trim() ===
            lines.map((el) => el.textContent).join(" "), "visual and spoken headlines disagree");
    },
    "pounce-trace"(p) {
      const sweep = all("sweep")[0];
      require(near(read("elapsed").dash, 1 - p) &&
        Math.abs(new DOMMatrix(getComputedStyle(sweep).transform).m41 - 537.6 * p) < 1 &&
        Math.abs(root.querySelector("#elapsed").valueAsNumber - 1000 * p) <=
          1, "cursor, elapsed line and time disagree");
      const buffered = cue?.dataset.mode === "buffer";
      require((root.querySelector("#first span").textContent === "waiting") === (buffered && p < 1) &&
        (root.querySelector("#last span").textContent === "waiting") ===
          p < 1, "delivery state disagrees with time");
    },
    "milo-console"(p) {
      const tape = read("ticket");
      if (p === 0.25)
        require(near(read("signal").alpha, 1) &&
          tape.dy < -0.9 * tape.h, "ticket printed before tuning");
      if (p === 0.5) require(tape.dy < 0 && tape.dy > -tape.h, "ticket did not advance");
      if (p === 1)
        require(near(tape.dy, 0) &&
          cue &&
          [...root.querySelectorAll("[data-fura-cue]")].indexOf(cue) === Number(root.dataset.channel) &&
          root.querySelector("#scope svg path") &&
          root.querySelector("#ticket").textContent.trim().slice(0, 2) ===
            String(Number(root.dataset.channel) + 1).padStart(2, "0"), "wrong ticket or signal");
    },
    "plume-review"(p) {
      const routes = all("route");
      require(routes.length > 0, "missing routes");
      if (p === 0.25)
        require(read("diff").alpha > read("source").alpha &&
          read("route").scale < 0.3, "expected edit before routes");
      if (p === 0.5 && routes.length > 1)
        require(read("route").scale > read("route", routes.length - 1).scale, "route stagger order");
      if (p === 1)
        require(routes.every((el) => visible(el) && el.getAttribute("href")) &&
          all("source")[0].textContent.trim() &&
          all("diff")[0].textContent.trim() &&
          all("count")[0].textContent ===
            routes.filter((el) => el.classList.contains("changed")).length +
              " of " +
              routes.length, "route selection and count disagree");
    },
  };
  const original = clock.progress;
  let checkpoint;
  const capture = () =>
    Array.from(root.querySelectorAll("[data-plume-track]"), (el) => {
      const s = getComputedStyle(el);
      return [s.transform, s.opacity, s.clipPath, s.strokeDashoffset];
    });
  try {
    // Revisit an intermediate frame backwards as well as forwards.
    for (const p of [0, 0.25, 0.5, 0.75, 1, sample, 0, sample, 1]) {
      clock.seek(p);
      require(near(clock.progress, p), "seek did not land at " + p);
      if (p === sample) {
        const signature = JSON.stringify(capture());
        require(!checkpoint || checkpoint === signature, "different frame after reversing to " + p);
        checkpoint = signature;
      }
      checks[name](p);
    }
  } catch (error) {
    return error.message;
  } finally {
    clock.seek(original);
  }
}
