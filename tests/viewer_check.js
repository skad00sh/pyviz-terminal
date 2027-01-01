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
    classList: { add() {}, remove() {}, toggle() {} },
    setAttribute() {}, addEventListener() {}, querySelector() { return null; }, scrollTo() {},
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
document.body = element();
global.window = {
  addEventListener() {}, focus() {}, matchMedia: () => ({ matches: false }),
};
// Animations move only when the checks below say so, and so does playing.
const frames = [], timers = [];
global.requestAnimationFrame = (draw) => frames.push(draw);
global.setTimeout = (next) => timers.push(next);
global.clearTimeout = () => { timers.length = 0; };
const clock = { frames, timers };

// Runs inside the page's script, so it can use its variables.
function check() {
  const page = { graph: checkView() };
  if (!$("lists").hidden) {
    $("lists").onclick();
    if (asGraphs) throw new Error("still drawn as a graph");
    page.lists = checkView();
  }
  return page;
}

// Checks the page as it is, with graphs drawn as graphs or as lists.
function checkView() {
  const fail = (text) => { throw new Error(text); };
  const total = DATA.steps.length;
  const report = { steps: [], objects: [], slides: [], tree: [], graphs: [] };

  // Boxes keep their place and never overlap. Long runs are sampled.
  const places = {};
  const jump = Math.ceil(total / 150);
  for (let index = 0; index < total; index += jump) {
    show(index);
    motion = null;
    drawDiagram();
    report.steps.push({
      title: $("where").textContent, output: $("output").textContent,
      marks: DATA.steps[index].marks.map(([name, , place]) => [name, place]),
    });
    if (/NaN|undefined/.test(svg.innerHTML + ($("tree").innerHTML || ""))) fail(`bad drawing at step ${index}`);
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

  // Nodes of a graph are apart from each other and inside the box.
  if (asGraphs) for (const { nodes, at, w, h } of Object.values(GRAPHS)) {
    nodes.forEach((name, i) => {
      const { x, y } = at[name];
      if (x < NODE_R || y < NODE_R || x > w - NODE_R || y > h - NODE_R) fail(`node ${name} is outside`);
      for (const other of nodes.slice(0, i)) {
        if (Math.hypot(at[other].x - x, at[other].y - y) < 2 * NODE_R + 4) fail(`nodes ${name} and ${other} touch`);
      }
    });
    report.graphs.push({ nodes, w, h });
  }

  // Calls in the tree do not overlap, and are below the one that made them.
  tree.places.forEach((place, i) => {
    const { parent, label } = DATA.calls[i];
    if (parent !== null && tree.places[parent].y >= place.y) fail("call above its caller");
    for (const other of tree.places.slice(0, i)) {
      if (other.y === place.y && Math.abs(other.x - place.x) < tree.nodeW) fail("calls overlap");
    }
    report.tree.push(label);
  });

  // Halfway through a change nothing is missing, and it ends as the new step.
  const curves = (html) => html.match(/M[^"]*C[^"]*/g) || [];
  for (let index = 1; index < total; index += jump) {
    for (const [from, to] of [[index - 1, index], [index, index - 1]]) {
      const now = scene(DATA.steps[to]);
      const change = plan(scene(DATA.steps[from]), now);
      for (const progress of [0, 0.3, 1]) {
        const html = drawChange(change, progress);
        if (/NaN|undefined/.test(html)) fail(`bad change to step ${to}`);
        if (progress < 1) continue;
        const ends = new Set(curves(html));
        if (!curves(drawStep(now)).every((curve) => ends.has(curve))) {
          fail(`arrows end in the wrong place at step ${to}`);
        }
      }
      if (from > to) continue;
      for (const [id, { slides }] of Object.entries(change.objects)) {
        if (slides.size) report.slides.push([now.boxes[id].label, [...slides]]);
      }
    }
  }

  // Playing goes through every step and stops at the end.
  if (total > 1 && total < 150) {
    const seen = [];
    show(0);
    $("play").onclick();
    while (clock.timers.length) {
      clock.timers.shift()();
      seen.push(current);
      let time = 0;
      while (clock.frames.length) clock.frames.shift()((time += 400));
      if (motion) fail("animation does not end");
    }
    if (seen.length !== total - 1) fail(`played ${seen.length} steps`);
    if ($("play").textContent !== "Play") fail("still playing at the end");
    show(0);
    $("play").onclick();
    $("next").onclick();
    if (clock.timers.length || current !== 1) fail("Next does not pause");
    motion = null;
  }

  for (const home of Object.values(homes)) {
    const step = DATA.steps.find((step) => home.id in step.heap);
    const object = DATA.pool[step.heap[home.id]];
    const fields = {};
    for (const [key, value] of object.items) fields[key] = value.text;
    report.objects.push({ type: object.type, fields, x: home.x, y: home.y });
  }

  // The view follows the running call down a deep stack and back up again.
  startView();
  show(0);
  motion = null;
  for (let index = 1; index < total; index += jump) {
    show(index);
    if (motion) view.y = motion.endY;
    motion = null;
    const { running } = drawFrames(DATA.steps[index], []);
    const top = running.y * view.k + view.y, bottom = top + running.h * view.k;
    if (top < 0 || (bottom > 600 && bottom - top < 570)) fail(`running call is out of view at step ${index}`);
    if (running.y * view.k + running.h * view.k < 580 && view.y !== 0) fail("view did not go back");
  }
  view.y = -5;
  show(0);
  motion = null;
  if (total > 1 && view.y !== -5) fail("the user's own place was not kept");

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

const run = new Function("clock", `${code}\n${checkView}\nreturn (${check})();`);
console.log(JSON.stringify(run(clock)));
