// Draws the weight chart with a dashed line for the target.
(function () {
  const canvas = document.getElementById("health-chart");
  if (!canvas || !window.Chart) return;
  const data = JSON.parse(document.getElementById("health-data").textContent);
  const rows = data.weights.map((entry) => ({ x: Date.parse(entry.date), y: entry.kg }));
  const oneDay = 24 * 60 * 60 * 1000;
  let start = rows[0].x;
  let end = rows[rows.length - 1].x;
  if (start === end) {
    // A single entry needs some width, or the target line has no length.
    start -= oneDay;
    end += oneDay;
  }
  const day = (value) => new Date(value).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
  let chart;

  function draw() {
    if (chart) chart.destroy();
    const styles = getComputedStyle(document.documentElement);
    const color = (name) => styles.getPropertyValue(name).trim();
    const accent = color("--gym-accent");
    const muted = color("--gym-muted");
    const line = color("--gym-line");
    const step = Math.max(1, Math.ceil((rows.length - 1) / 3));
    const ticks = rows.filter((row, index) => (rows.length - 1 - index) % step === 0).map((row) => ({ value: row.x }));
    const datasets = [{ label: "Weight", data: rows, borderColor: accent, backgroundColor: accent, borderWidth: 2, pointRadius: 3, clip: 8 }];
    if (data.target !== null) {
      datasets.push({
        label: "Target",
        data: [{ x: start, y: data.target }, { x: end, y: data.target }],
        borderColor: muted,
        borderWidth: 2,
        borderDash: [6, 6],
        pointRadius: 0,
        pointHitRadius: 0,
      });
    }
    chart = new Chart(canvas, {
      type: "line",
      data: { datasets },
      options: {
        animation: false,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { title: (items) => day(items[0].parsed.x), label: (item) => `${item.parsed.y} kg` } },
        },
        scales: {
          x: {
            type: "linear",
            min: start,
            max: end,
            afterBuildTicks: (axis) => { axis.ticks = ticks; },
            ticks: { color: muted, maxRotation: 0, callback: day },
            grid: { display: false },
            border: { color: line },
          },
          y: { grace: "10%", ticks: { color: muted, maxTicksLimit: 6 }, grid: { color: line }, border: { display: false } },
        },
      },
    });
  }

  draw();
  new MutationObserver(draw).observe(document.documentElement, { attributeFilter: ["data-bs-theme"] });
})();
