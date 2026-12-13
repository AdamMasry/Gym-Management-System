// Draws a 20 kg bar with the plates that make up the weight.
// It stays hidden when standard plates cannot make the weight.
function drawLoadedBar(box, kg) {
  const plates = [
    [25, "#b5473d", 100], [20, "#47729f", 100], [15, "#c7a042", 92], [10, "#4f8a61", 80],
    [5, "#d5d3cc", 60], [2.5, "#6d747b", 46], [1.25, "#9aa0a6", 36],
  ];
  const used = [];
  let side = (kg - 20) / 2;
  plates.forEach((plate) => {
    while (side >= plate[0]) {
      side -= plate[0];
      used.push(plate);
    }
  });
  box.hidden = kg < 20 || side > 0 || used.length > 6;
  if (box.hidden) return;

  let svg = '<svg viewBox="0 0 400 108" aria-hidden="true"><rect x="8" y="51" width="384" height="6" rx="3" fill="#8b9299"/>';
  [-1, 1].forEach((sign) => {
    const start = 200 + sign * 56;
    let gap = 8;
    svg += `<rect x="${start - 3}" y="44" width="6" height="20" rx="2" fill="#8b9299"/>`;
    used.forEach(([weight, color, height]) => {
      const width = weight >= 10 ? 18 : 10;
      const x = sign > 0 ? start + gap : start - gap - width;
      svg += `<rect x="${x}" y="${54 - height / 2}" width="${width}" height="${height}" rx="3" fill="${color}"/>`;
      gap += width + 2;
    });
    const end = sign > 0 ? start + gap : start - gap - 8;
    svg += `<rect x="${end}" y="48" width="8" height="12" rx="2" fill="#8b9299"/>`;
  });
  const names = used.map((plate) => plate[0]).join(" + ");
  const note = names ? `20 kg bar, ${names} kg on each side` : "20 kg bar with no plates";
  box.innerHTML = `${svg}</svg><p>${note}</p>`;
}

document.querySelectorAll("[data-bar-kg]").forEach((box) => drawLoadedBar(box, Number(box.dataset.barKg)));

// Lift and Body Weight tabs
(function () {
  const tabs = document.querySelectorAll("[data-log-tab]");
  tabs.forEach((tab) => {
    tab.addEventListener("click", (event) => {
      event.preventDefault();
      tabs.forEach((other) => {
        const active = other === tab;
        other.classList.toggle("is-on", active);
        if (active) other.setAttribute("aria-current", "true");
        else other.removeAttribute("aria-current");
        document.getElementById(`log-${other.dataset.logTab}`).hidden = !active;
      });
    });
  });
})();

// Charts
(function () {
  const dataTag = document.getElementById("progress-data");
  if (!dataTag) return;
  const data = JSON.parse(dataTag.textContent);
  const lifted = JSON.parse(document.getElementById("lifted-data").textContent);
  const charts = {};
  const day = (value) => new Date(value).toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });

  function drawChart(canvas, points, colorName) {
    if (!window.Chart) return;
    if (charts[canvas.id]) charts[canvas.id].destroy();
    const styles = getComputedStyle(document.documentElement);
    const color = styles.getPropertyValue(colorName).trim();
    const muted = styles.getPropertyValue("--gym-muted").trim();
    const line = styles.getPropertyValue("--gym-line").trim();
    const rows = points.map((point) => ({ x: Date.parse(point.date), y: point.kg }));
    const days = [...new Set(rows.map((row) => row.x))];
    const step = Math.max(1, Math.ceil((days.length - 1) / 3));
    const ticks = days.filter((value, index) => index % step === 0);
    charts[canvas.id] = new Chart(canvas, {
      type: "line",
      data: { datasets: [{ data: rows, borderColor: color, backgroundColor: color, borderWidth: 2, pointRadius: 3 }] },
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
            afterBuildTicks: (axis) => { axis.ticks = ticks.map((value) => ({ value })); },
            ticks: { color: muted, maxRotation: 0, callback: day },
            grid: { display: false },
            border: { color: line },
          },
          y: { grace: "10%", ticks: { color: muted, maxTicksLimit: 6 }, grid: { color: line }, border: { display: false } },
        },
      },
    });
  }

  const picker = document.getElementById("lift-exercise");

  function drawAll() {
    const weightCanvas = document.getElementById("weight-chart");
    if (weightCanvas) drawChart(weightCanvas, data.weights, "--gym-muted");
    if (!picker) return;
    const points = data.lifts[picker.value];
    const first = points[0];
    const last = points[points.length - 1];
    const change = Math.round((last.kg - first.kg) * 10) / 10;
    const changeText = document.getElementById("lift-change");
    document.getElementById("lift-kg").textContent = last.kg.toFixed(1);
    if (points.length < 2) changeText.textContent = `First entry on ${day(first.date)}`;
    else if (change === 0) changeText.textContent = `Same as ${day(first.date)}`;
    else changeText.textContent = `${change > 0 ? "Up" : "Down"} ${Math.abs(change)} kg since ${day(first.date)}`;
    const bar = document.getElementById("lift-bar");
    const info = lifted.find((lift) => lift.name === picker.value);
    if (info.barbell) drawLoadedBar(bar, last.kg);
    else bar.hidden = true;
    drawChart(document.getElementById("lift-chart"), points, "--gym-accent");
  }

  drawAll();
  if (picker) picker.addEventListener("change", drawAll);
  new MutationObserver(drawAll).observe(document.documentElement, { attributeFilter: ["data-bs-theme"] });
})();

// Exercise picker. Without JavaScript the field is still a normal text box.
(function () {
  const input = document.getElementById("id_lift-exercise");
  const liftedTag = document.getElementById("lifted-data");
  if (!input || !liftedTag) return;
  const searchUrl = document.getElementById("log-lift").dataset.searchUrl;
  const lifted = JSON.parse(liftedTag.textContent).filter((lift) => lift.can_pick);

  const menu = document.createElement("div");
  menu.className = "pick-menu";
  menu.hidden = true;
  const picked = document.createElement("div");
  picked.className = "pick-done";
  picked.hidden = true;
  input.after(menu, picked);
  input.setAttribute("autocomplete", "off");

  function thumb(image) {
    const box = document.createElement("span");
    box.className = "ex-thumb";
    if (image) {
      const img = document.createElement("img");
      img.src = image;
      img.alt = "";
      box.append(img);
    }
    return box;
  }

  function label(name, detail) {
    const box = document.createElement("span");
    const strong = document.createElement("b");
    strong.textContent = name;
    box.append(strong);
    if (detail) {
      const small = document.createElement("small");
      small.textContent = detail;
      box.append(small);
    }
    return box;
  }

  function choose(name, detail, image) {
    input.value = name;
    input.hidden = true;
    menu.hidden = true;
    const change = document.createElement("button");
    change.type = "button";
    change.className = "btn btn-quiet btn-sm";
    change.textContent = "Change";
    change.addEventListener("click", () => {
      picked.hidden = true;
      input.hidden = false;
      input.focus();
      input.select();
    });
    picked.replaceChildren(thumb(image), label(name, detail), change);
    picked.hidden = false;
    document.getElementById("id_lift-weight_kg").focus();
  }

  function option(item, detail, side) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "pick-option";
    button.append(thumb(item.image), label(item.name, detail));
    if (side) {
      const em = document.createElement("em");
      em.textContent = side;
      button.append(em);
    }
    button.addEventListener("click", () => choose(item.name, item.detail, item.image));
    return button;
  }

  function heading(text) {
    const title = document.createElement("p");
    title.textContent = text;
    return title;
  }

  function show(text, results) {
    const words = text.toLowerCase().split(/\s+/).filter(Boolean);
    const before = lifted.filter((lift) => words.every((word) => lift.name.toLowerCase().includes(word))).slice(0, 4);
    const names = before.map((lift) => lift.name);
    const library = results.filter((item) => !names.includes(item.name));
    const parts = [];
    if (before.length) parts.push(heading("Lifted Before"), ...before.map((lift) => option(lift, "", `${lift.kg} kg`)));
    if (library.length) parts.push(heading("Library"), ...library.map((item) => option(item, item.detail)));
    const exact = [...before, ...library].some((item) => item.name.toLowerCase() === text.toLowerCase());
    if (text && !exact) {
      const own = document.createElement("button");
      own.type = "button";
      own.className = "pick-own";
      own.textContent = `Use "${text}" as my own name`;
      own.addEventListener("click", () => choose(text, "My own name", ""));
      parts.push(own);
    }
    menu.replaceChildren(...parts);
    menu.hidden = parts.length === 0;
  }

  let timer;
  let latest = 0;
  function search() {
    const text = input.value.trim();
    const number = ++latest;
    clearTimeout(timer);
    show(text, []);
    if (!text) return;
    timer = setTimeout(async () => {
      try {
        const response = await fetch(`${searchUrl}?q=${encodeURIComponent(text)}`);
        if (!response.ok) return;
        const body = await response.json();
        if (number === latest && !input.hidden) show(text, body.results);
      } catch (error) {
        // The member can still type a name when the search fails.
      }
    }, 200);
  }

  input.addEventListener("input", search);
  input.addEventListener("focus", search);
  document.addEventListener("click", (event) => {
    if (!menu.contains(event.target) && event.target !== input) menu.hidden = true;
  });
  input.closest(".field").addEventListener("keydown", (event) => {
    if (event.key === "Escape") menu.hidden = true;
  });
})();
