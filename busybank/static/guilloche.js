// Draws the fine interlaced line pattern found on banknotes.
(() => {
  const canvas = document.getElementById("guilloche");
  const context = canvas.getContext("2d");

  function draw() {
    const { width, height } = canvas.getBoundingClientRect();
    const scale = window.devicePixelRatio || 1;
    canvas.width = width * scale;
    canvas.height = height * scale;
    context.scale(scale, scale);
    context.translate(width * 0.98, height * 0.1);
    context.lineWidth = 0.8;

    const size = Math.max(width, height) * 0.5;
    const rings = 26;
    for (let ring = 0; ring < rings; ring++) {
      const phase = (ring / rings) * Math.PI * 2;
      context.beginPath();
      for (let step = 0; step <= 720; step++) {
        const angle = (step / 720) * Math.PI * 2;
        const wave = Math.sin(angle * 12 + phase) * 0.13 + Math.sin(angle * 5 - phase) * 0.09;
        const radius = size * (0.62 + wave);
        context.lineTo(Math.cos(angle) * radius, Math.sin(angle) * radius);
      }
      context.strokeStyle = ring % 5 === 0 ? "rgba(242, 194, 48, .42)" : "rgba(190, 228, 214, .24)";
      context.stroke();
    }
  }

  new ResizeObserver(draw).observe(canvas);
})();
