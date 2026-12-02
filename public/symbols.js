(function () {
  const glyphs = {
    wisp: '<path d="M12 2c5 0 8 4 8 10v9l-4-2-4 3-4-3-4 2v-9c0-6 3-10 8-10Z" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M9 10h.2m5.6 0h.2M10 15q2 2 4 0" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
    cobweb: '<path d="M3 3v18h18M3 3l18 18M3 10q8 0 11 11M3 16q5 0 5 5M10 3q0 8 11 11M16 3q0 5 5 5" fill="none" stroke="currentColor" stroke-width="1.25"/>',
    moon: '<path d="M19 3a9 9 0 1 0 2 16A10 10 0 0 1 19 3Z" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="m6 5 1-2m10 18 2 1" stroke="currentColor" stroke-width="1.3"/>',
    rune: '<path d="M5 21 9 3h7l3 18M7 13h11M10 7h6M8 18h9" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="square"/>',
    potion: '<path d="M9 3h6m-5 0v6l-5 8a3 3 0 0 0 3 4h8a3 3 0 0 0 3-4l-5-8V3M7 15h10" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="m10 17 2-2 2 2" fill="none" stroke="currentColor" stroke-width="1.2"/>',
    sparkle: '<path d="m12 2 2.2 7.8L22 12l-7.8 2.2L12 22l-2.2-7.8L2 12l7.8-2.2L12 2Zm8 14 .9 3.1L24 20l-3.1.9L20 24l-.9-3.1L16 20l3.1-.9L20 16Z" fill="none" stroke="currentColor" stroke-width="1.4"/>',
    bat: '<path d="M3 7 2 3l7 4 3-2 3 2 7-4-1 4 2 8-5-3-3 5-3-3-3 3-3-5-5 3 2-8Z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="miter"/><circle cx="10" cy="10" r=".8" fill="currentColor"/><circle cx="14" cy="10" r=".8" fill="currentColor"/>',
    ember: '<path d="M13 2q2 6-2 8 0-3-3-4 1 5-3 8a7 7 0 1 0 13-1q-2-2-1-5-4 2-4 6-3-2 0-12Z" fill="none" stroke="currentColor" stroke-width="1.6"/>',
    claw: '<path d="M5 3 9 15m3-13 1 14m6-12-3 12M4 20l4-4 4 3 4-4 4 3" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="square"/>',
    skull: '<path d="M12 3a8 8 0 0 0-5 14v4h10v-4a8 8 0 0 0-5-14Z" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M8 11h2v2H8zm6 0h2v2h-2zm-3 5h2v2h-2z" fill="currentColor"/>',
    mist: '<path d="M4 8h13a3 3 0 1 0-3-3M2 12h17a3 3 0 1 1-3 3M5 17h9a3 3 0 1 1-3 3" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>',
    scythe: '<path d="M5 21 18 5m-2-2q7-1 7 6-4-3-8-1" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="square"/>',
    skeleton_key: '<circle cx="8" cy="10" r="4" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="m11 13 9 9m-4-4 3-3m-6 0 3-3" fill="none" stroke="currentColor" stroke-width="1.8"/>',
    crescent_moon: '<path d="M18 3a9 9 0 1 0 3 16A10 10 0 0 1 18 3Z" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="m7 4 1-2m11 18 2 1" stroke="currentColor" stroke-width="1.3"/>',
    magic_star: '<path d="m12 2 2.4 7.6L22 12l-7.6 2.4L12 22l-2.4-7.6L2 12l7.6-2.4L12 2Z" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="m19 2 .8 2.2L22 5l-2.2.8L19 8l-.8-2.2L16 5l2.2-.8L19 2Z" fill="currentColor"/>',
    broken_chain: '<path d="m8 7 2-2a4 4 0 0 1 6 5l-2 2M16 17l-2 2a4 4 0 0 1-6-5l2-2m2-1 2-2m-5 2 2 2" fill="none" stroke="currentColor" stroke-width="1.7"/>',
    bat_swarm: '<path d="m2 8-.5-3 5 3 2-1 2 1 5-3-.5 3 1 5-4-2-2 3-2-2-2 2-2-3-4 2Zm13 8-.4-2 3 2 1-.7 1 .7 3-2-.4 2 1 3-2-1-2 2-2-2-2 1Z" fill="none" stroke="currentColor" stroke-width="1.35"/>',
    lightning: '<path d="M14 2 5 13h6l-1 9 9-12h-6l1-8Z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="miter"/>',
    spider: '<path d="M12 9a4 4 0 1 0 0 8 4 4 0 0 0 0-8Zm0-3v3m-4 2L4 8m4 6H3m6 2-3 4m10-9 4-3m-4 6h6m-6 2 3 4" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M12 1v5" stroke="currentColor" stroke-width="1"/>',
    red_skull: '<path d="M12 2a8 8 0 0 0-5 14v5h10v-5a8 8 0 0 0-5-14Z" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="M7.5 10 10 13l-2 2m8.5-5L14 13l2 2m-5-1v4" fill="none" stroke="currentColor" stroke-width="1.5"/>',
    claw_mark: '<path d="m5 3 3 12m3-13 1 14m6-11-3 12M4 20l4-3 4 2 4-3 4 2" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="square"/>',
    iron_chain: '<path d="M8 3H5a3 3 0 0 0 0 6h3m8 0h3a3 3 0 0 0 0-6h-3M8 6h8m-8 9H5a3 3 0 0 0 0 6h3m8 0h3a3 3 0 0 0 0-6h-3m-8 3h8m-4-9v3" fill="none" stroke="currentColor" stroke-width="1.7"/>',
    flaming_skull: '<path d="M12 2q-2 4 1 6 0-3 3-4-1 4 2 6a8 8 0 1 1-12 0q3-2 2-5 4 2 4 5 2-3 0-8Z" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M8 13h2v2H8zm6 0h2v2h-2zm-3 4h2v2h-2z" fill="currentColor"/>',
    crossed_scythes: '<path d="M5 21 18 4m-2-1q7-1 7 6-4-3-8-1M19 21 6 4m2-1Q1 2 1 9q4-3 8-1" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="square"/>',
    cursed_rune: '<path d="M5 21 9 3h7l3 18M7 13h11m-8-6h6M8 18h9" fill="none" stroke="currentColor" stroke-width="1.7"/><circle cx="12" cy="13" r="2" fill="none" stroke="currentColor" stroke-width="1.2"/>',
  };

  const positions = [
    [16, 20], [78, 16], [11, 48], [86, 45], [20, 77], [75, 82],
    [40, 12], [57, 14], [6, 34], [92, 30], [9, 66], [91, 67],
    [32, 88], [60, 90], [28, 29], [69, 33], [27, 57], [70, 61],
    [45, 28], [54, 72], [38, 42], [64, 48], [18, 60], [82, 57],
    [49, 18], [50, 84], [36, 68], [65, 24],
  ];

  let generation = 0;

  function render(layer, effect) {
    if (!layer) return;
    const renderId = ++generation;
    const data = effect && typeof effect === "object" ? effect : {};
    const names = Array.isArray(data.symbols)
      ? data.symbols.filter((name) => Object.prototype.hasOwnProperty.call(glyphs, name))
      : [];
    const count = Math.max(0, Math.min(12, Number(data.particle_count) || 0));
    const mood = data.effect || "idle";
    layer.replaceChildren();
    layer.dataset.effect = mood;
    layer.className = `halloween-symbol-layer effect-${mood}`;
    if (!names.length || !count) return;

    let remaining = 0;
    const scheduleAmbientCycle = () => {
      if (remaining || renderId !== generation || !["idle", "lockdown"].includes(mood)) return;
      window.setTimeout(() => {
        if (renderId === generation) render(layer, data);
      }, mood === "lockdown" ? 350 : 180);
    };

    for (let index = 0; index < count; index += 1) {
      const key = names[index % names.length];
      const [x, y] = positions[index];
      const particle = document.createElement("span");
      particle.className = "halloween-symbol";
      particle.dataset.symbol = key;
      particle.style.setProperty("--symbol-x", `${x}%`);
      particle.style.setProperty("--symbol-y", `${y}%`);
      particle.style.setProperty("--symbol-dx", `${(x - 50) * 0.25}%`);
      particle.style.setProperty("--symbol-dy", `${(y - 50) * 0.25}%`);
      particle.style.setProperty("--symbol-delay", `${-(index % 7) * 0.43}s`);
      particle.style.setProperty("--symbol-duration", `${5.2 + (index % 5) * 0.9}s`);
      particle.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${glyphs[key]}</svg>`;
      layer.appendChild(particle);
      remaining += 1;
      let removed = false;
      const cleanup = () => {
        if (removed) return;
        removed = true;
        particle.remove();
        remaining -= 1;
        scheduleAmbientCycle();
      };
      particle.addEventListener("animationend", cleanup, { once: true });
      window.setTimeout(cleanup, (mood === "idle" ? 11 : mood === "lockdown" ? 2.4 : 3.2) * 1000);
    }
  }

  window.CryptKeeperSymbols = { render };
})();
