// Runs the script of a page made by build_viewer without a browser, and checks
// the diagram at each step. Used by test_viewer.py:
//   node viewer_check.js page.html
// Prints what the page shows as JSON, or fails with the first problem found.
const fs = require("fs");

const html = fs.readFileSync(process.argv[2], "utf8");
const scripts = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)];
if (scripts.length !== 2) throw new Error(`${scripts.length} scripts, not 2`);
const [data, code] = scripts.map((match) => match[1]);

// Just enough of a browser for the script to run.
const elements = {};
function element() {
  return {
    style: {}, dataset: {}, children: [], clientWidth: 700, clientHeight: 600,
    classList: { add() {}, remove() {} },
    setAttribute() {}, addEventListener() {}, querySelector() { return null; },
  };
}
global.document = {
  getElementById(id) {
    if (!elements[id]) elements[id] = element();
    return elements[id];
  },
  querySelectorAll: () => [],
};
document.getElementById("data").textContent = data;
global.window = { addEventListener() {}, focus() {} };
global.requestAnimationFrame = () => 0;

// Runs inside the page's script, so it can use its variables.
function check() {
  const fail = (text) => { throw new Error(text); };
  const total = DATA.steps.length;
  const report = { steps: [], objects: [] };

  // Boxes keep their place and never overlap. Long runs are sampled.
  const places = {};
  const jump = Math.ceil(total / 150);
  for (let index = 0; index < total; index += jump) {
    show(index);
    drawDiagram();
    report.steps.push({
      title: $("where").textContent, output: $("output").textContent,
    });
    if (/NaN|undefined/.test(svg.innerHTML)) fail(`bad drawing at step ${index}`);
    const drawn = Object.values(boxes);
    if (drawn.length !== Object.keys(DATA.steps[index].heap).length) {
      fail(`missing box at step ${index}`);
    }
    drawn.forEach((box, i) => {
      const place = `${box.x},${box.y}`;
      places[box.id] = places[box.id] || place;
      if (places[box.id] !== place) fail(`box moved at step ${index}`);
      for (const other of drawn.slice(0, i)) {
        if (overlaps(box, other, 0)) fail(`boxes overlap at step ${index}`);
      }
    });
  }

  for (const home of Object.values(homes)) {
    const step = DATA.steps.find((step) => home.id in step.heap);
    const object = DATA.pool[step.heap[home.id]];
    const fields = {};
    for (const [key, value] of object.items) fields[key] = value.text;
    report.objects.push({ type: object.type, fields, x: home.x, y: home.y });
  }

  // Dropping a box where a later object belongs makes that object give way.
  const first = DATA.steps.findIndex((step) => Object.keys(step.heap).length);
  if (first >= 0) {
    current = first;
    drawDiagram();
    const id = Object.keys(boxes)[0];
    const later = Object.values(homes).filter(
      (home) => !boxes[home.id] && together(home.id, id));
    if (later.length) {
      const dragged = grab({ dataset: { object: id } });
      dragged.x = later[0].x;
      dragged.y = later[0].y;
      makeRoom(id);
      const box = { id, x: dragged.x, y: dragged.y, ...SIZE[id] };
      for (const { id: other } of later) {
        if (overlaps(box, homes[other], 0)) fail("dragged box is in the way");
      }
    }
  }
  return report;
}

const run = new Function(`${code}\nreturn (${check})();`);
console.log(JSON.stringify(run()));
