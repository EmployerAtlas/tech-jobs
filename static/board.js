// The board works without JavaScript; this adds filters that search at once, and the job beside the list.
// ?ref=readme has been counted: a link copied from here must not count again.
if (new URLSearchParams(location.search).has("ref")) {
  const here = new URL(location);
  here.searchParams.delete("ref");
  history.replaceState(null, "", here);
}
const form = document.querySelector("#search");
for (const s of document.querySelectorAll(".filters select")) s.addEventListener("change", () => form.requestSubmit());
// Leave empty fields out of the address, so links stay short.
form?.addEventListener("submit", () => {
  for (const f of form.elements) if (f.name && !f.value.trim()) f.disabled = true;
});
// Coming back to a page: show the filters this page was made with, not the ones chosen just before leaving it.
addEventListener("pageshow", () => {
  for (const f of form?.elements ?? []) f.disabled = false;
  form?.reset();
});

const pane = document.querySelector(".pane"), beside = matchMedia("(min-width: 1000px)");
let latest = 0;
document.querySelector(".jobs-list")?.addEventListener("click", async (e) => {
  const card = e.target.closest(".job-card"), link = card?.querySelector(".job-title-link"), on = e.target.closest("a");
  if (!card || (on && on !== link) || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || getSelection().toString()) return;
  if (!beside.matches) { if (!on) location.href = link.href; return; }    // small screens open the job's own page
  e.preventDefault();
  const turn = ++latest;
  try {
    const page = new DOMParser().parseFromString(await (await fetch(link.href)).text(), "text/html");
    const job = page.querySelector(".detail");
    if (!job) throw new Error("job is gone");
    if (turn !== latest) return;
    const h = document.createElement("h2");     // the page keeps one main heading
    h.textContent = job.querySelector("h1").textContent;
    job.querySelector("h1").replaceWith(h);
    pane.replaceChildren(document.adoptNode(job));
    pane.scrollTop = 0;
    document.querySelector(".job-card.on")?.classList.remove("on");
    card.classList.add("on");
  } catch { if (turn === latest) location.href = link.href; }
});
