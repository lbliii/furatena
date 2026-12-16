// Optional cover recipes. Plume owns clocks, remounts, cancellation and reduced motion.
(() => {
  const motion = window.PlumeMotion;
  if (!motion?.choreograph || window.FuraDocs?.sceneRecipes) return;
  const settle = "cubic-bezier(.2,.72,.22,1)";
  function register(name, recipe) {
    try {
      motion.choreograph(name, recipe, {isolate: true});
    } catch (error) {
      // Older publishers register a definition atomically. One malformed
      // recipe must never prevent unrelated scenes from being registered.
      console.error("Furatena scene", name, error);
    }
  }
  function owns(root, element) {
    return element?.closest("[data-plume-timeline]") === root;
  }
  function track(target, frames, at = 0, end = 1, stagger = 0) {
    return {target, frames, at, end, stagger, easing: settle};
  }
  function replay({root, clock, signal}) {
    clock.seek(1);
    const play = event => {
      const cue = event.target.closest("[data-fura-cue]");
      if (!owns(root, cue) || cue.matches("button") !== (event.type === "click")) return;
      if (clock.replay) return clock.replay();
      if (!motion.canMove(root)) return clock.seek(1);
      clock.seek(0);
      clock.play();
    };
    root.addEventListener("change", play, {signal});
    root.addEventListener("click", play, {signal});
    for (const control of root.querySelectorAll("[data-fura-cue]")) {
      if (!owns(root, control)) continue;
      if (control.matches("button[data-fura-replay]")) {
        control.hidden = false;
        signal.addEventListener("abort", () => { control.hidden = true; }, {once: true});
      }
    }
  }

  // A reversible stack. The inserted layer seats before its cover closes.
  register("fura-fit", {
    duration: 740,
    tracks: [
      track("guide", [{opacity: 1}, {opacity: 0}], 0, .28),
      track("insert", [{transform: "translateY(0)"}, {transform: "translateY(var(--fit-insert))"}], .06, .72),
      track("lid", [{transform: "translateY(0)"}, {transform: "translateY(var(--fit-lid))"}], .25),
      track("drawing", [{transform: "translateY(0)"}, {transform: "translateY(-12%)"}])
    ],
    setup({root, clock, signal}) {
      const sync = () => {
        const toggle = [...root.querySelectorAll("input[data-fura-cue]")].find(el => owns(root, el));
        if (toggle) clock.seek(Number(toggle.checked));
      };
      sync();
      root.addEventListener("change", ({target}) => {
        if (owns(root, target) && target.matches("input[data-fura-cue]")) {
          clock.to(Number(target.checked));
        }
      }, {signal});
      window.addEventListener("pageshow", sync, {signal});
    }
  });

  register("fura-fold", {
    duration: 460, setup: replay,
    tracks: [
      track("leaf", [
        {transform: "perspective(850px) rotateX(-35deg)", opacity: .28},
        {transform: "perspective(850px) rotateX(0deg)", opacity: 1}
      ], 0, .86),
      track("imprint", [{transform: "translateY(-6px)", opacity: .2}, {transform: "none", opacity: 1}], .32)
    ]
  });

  register("fura-press", {
    duration: 530, setup: replay,
    tracks: [
      track("print", [
        {clipPath: "inset(0 0 98% 0)"}, {clipPath: "inset(0 0 0% 0)"}
      ], 0, .88),
      track("registration", [{opacity: .2}, {opacity: 1}], 0, .42, .12),
      track("caption", [{opacity: .4}, {opacity: 1}], .5)
    ]
  });

  register("fura-edition", {
    duration: 410, setup: replay,
    tracks: [
      track("line", [
        {transform: "translateX(-24px)", opacity: .24},
        {transform: "translateX(0)", opacity: 1}
      ], 0, .68, .16),
      track("flash", [{opacity: .2}, {opacity: 1}], 0, .35)
    ]
  });

  register("fura-relay", {
    duration: 1440,
    setup(context) {
      replay(context);
      const {root, clock, signal} = context;
      const steps = root.querySelector("[data-fura-steps]");
      if (!steps) return;
      const stops = steps.querySelectorAll("[data-fura-stop]");
      const captions = root.querySelectorAll("[data-fura-note]");
      for (const button of stops) {
        button.addEventListener("click", () => clock.to(Number(button.dataset.furaStop)), {signal});
      }
      let current;
      clock.subscribe(progress => {
        const stage = progress < .4 ? "0" : progress <= .6 ? "0.5" : "1";
        if (stage === current) return;
        current = stage;
        stops.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.furaStop === stage)));
        captions.forEach(line => { line.hidden = line.dataset.furaNote !== stage; });
      });
      steps.hidden = false;
      return () => {
        steps.hidden = true;
        captions.forEach(line => { line.hidden = false; });
      };
    },
    tracks: [
      {target: "packet", easing: "linear", frames: [
        {transform: "translateX(0px)"}, {transform: "translateX(220px)", offset: .4},
        {transform: "translateX(220px)", offset: .6}, {transform: "translateX(440px)"}
      ]},
      track("hop", [{opacity: .3}, {opacity: 1}], 0, .2, .4)
    ]
  });
  (window.FuraDocs ??= {}).sceneRecipes = true;
})();
