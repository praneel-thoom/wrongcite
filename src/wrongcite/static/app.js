const $ = (id) => document.getElementById(id);
const button = document.querySelector("#upload button");

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function showError(message) {
  $("error").textContent = message || "";
  $("error").hidden = !message;
}

async function call(url, options) {
  const response = await fetch(url, options);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof body.detail === "string" ? body.detail : "Something went wrong.";
    throw Object.assign(new Error(detail), { status: response.status });
  }
  return body;
}

function card(row, flagged) {
  const box = el("article", "", flagged ? "flag" : "");
  const sentence = el("p");
  row.sentence.split("[CIT]").forEach((part, i) => {
    if (i) sentence.append(el("mark", "[this citation]"));
    sentence.append(part);
  });
  box.append(sentence);
  const target = el("p");
  target.append("Cites: ");
  if (/^https:\/\//.test(row.url)) {
    const link = el("a", row.title);
    link.href = row.url;
    link.rel = "noreferrer";
    target.append(link);
  } else {
    target.append(row.title || row.reference);
  }
  box.append(target);
  if (row.note) box.append(el("p", row.note, "soft"));
  return box;
}

function group(parent, title, note, rows, flagged, folded) {
  if (!rows.length) return;
  const box = el(folded ? "details" : "section");
  box.append(el(folded ? "summary" : "h2", `${title} (${rows.length})`));
  if (note) box.append(el("p", note, "soft"));
  rows.forEach((row) => box.append(card(row, flagged)));
  parent.append(box);
}

function showReport(job) {
  const rows = job.report.rows;
  const pick = (...names) => rows.filter((r) => names.includes(r.verdict));
  const flagged = pick("check", "id_mismatch");
  const checked = flagged.length + pick("fits").length;
  const box = $("results");
  box.replaceChildren();
  let heading = `Nothing stood out in the ${checked} citations checked`;
  if (!checked) heading = "None of the citations could be checked";
  else if (flagged.length) heading = `${flagged.length} of ${checked} citations checked are worth a look`;
  box.append(el("h2", heading));
  const more = job.report.skipped ? ` ${job.report.skipped} more citations were over the limit and weren't checked.` : "";
  box.append(el("p", `${job.name}.${more}`, "soft"));
  group(box, "Worth a look",
    "The cited paper doesn't look like the one the sentence means. Good citations get flagged too, so check before changing anything.",
    flagged, true, false);
  group(box, "Paper not found",
    "It isn't in the databases searched. Books, websites and some papers are normal here, but a made-up reference would also show up here.",
    pick("not_found"), false, true);
  group(box, "Couldn't check",
    "A database didn't answer, or it had no abstract to compare with.",
    pick("unavailable", "no_abstract"), false, true);
  group(box, "Looks like a fit", "", pick("fits"), false, true);
  box.hidden = false;
}

function showProgress(job) {
  const p = job.progress;
  let text = "Reading the PDF", value = 0, max = 0;
  if (job.state === "queued") {
    text = job.ahead ? `Waiting. ${job.ahead} ahead of you` : "Starting";
  } else if (p.to_judge !== null) {
    [value, max] = [p.judged, p.to_judge];
    text = `Checking citations: ${value} of ${max}`;
  } else if (p.references !== null) {
    [value, max] = [p.looked_up, p.references];
    text = `Finding the cited papers: ${value} of ${max}`;
  }
  $("step").textContent = text;
  if (max) { $("bar").max = max; $("bar").value = value; } else $("bar").removeAttribute("value");
}

let watching = "";
async function watch(id) {
  watching = id;
  $("results").hidden = true;
  $("retry").hidden = true;
  showError("");
  while (watching === id) {
    let job;
    try {
      job = await call(`/api/jobs/${encodeURIComponent(id)}`);
    } catch (e) {
      if (e.status === 404) {
        $("working").hidden = true;
        showError(e.message);
        break;
      }
      $("step").textContent = "Lost the connection. Trying again";
    }
    if (job) {
      const busy = job.state === "queued" || job.state === "running";
      $("working").hidden = !busy;
      if (busy) showProgress(job);
      else {
        if (job.report) showReport(job);
        showError(job.error);
        $("retry").hidden = job.state !== "stopped";
        break;
      }
    }
    await new Promise((done) => setTimeout(done, 2000));
  }
  button.disabled = false;
}

$("upload").addEventListener("submit", async (event) => {
  event.preventDefault();
  button.disabled = true;
  showError("");
  try {
    const { id } = await call("/api/jobs", { method: "POST", body: new FormData(event.target) });
    history.pushState(null, "", `#${id}`);
    watch(id);
  } catch (e) {
    showError(e.message);
    button.disabled = false;
  }
});

$("retry").addEventListener("click", async () => {
  const id = watching;
  try {
    await call(`/api/jobs/${encodeURIComponent(id)}/retry`, { method: "POST" });
    watch(id);
  } catch (e) {
    showError(e.message);
  }
});

function open() {
  const id = location.hash.slice(1);
  if (id) watch(id);
  else { watching = ""; $("working").hidden = $("results").hidden = $("retry").hidden = true; showError(""); }
}
window.addEventListener("popstate", open);
call("/api/limits").then((l) => {
  $("limits").textContent = `One PDF, up to ${l.mb} MB and ${l.pages} pages. Up to ${l.citations} citations are checked, covering every reference once before repeating any.${l.papers ? ` You can check ${l.papers} papers a day.` : ""} The PDF is deleted after the check, and results after about ${l.hours} hours.`;
}).catch(() => {});
open();
