import { destination, features, hint, roots } from "./feature-index.js";

const trigger = document.querySelector(".feature-trigger");
const dialog = document.createElement("dialog");
dialog.className = "feature-finder";
dialog.setAttribute("aria-labelledby", "feature-title");
dialog.innerHTML = `
  <div class="finder-head"><h2 id="feature-title">查找功能</h2>
    <button type="button" class="finder-close" aria-label="关闭功能查找">×</button></div>
  <input type="search" class="finder-field" aria-label="搜索功能或工作任务" autocomplete="off">
  <p class="finder-count" role="status" aria-live="polite"></p>
  <div class="finder-results" role="group" aria-label="匹配功能"></div>`;
document.body.append(dialog);
const field = dialog.querySelector("input");
const results = dialog.querySelector(".finder-results");
const count = dialog.querySelector(".finder-count");
const shortcut = /Mac|iPad|iPhone/.test(navigator.platform) ? "⌘ K" : "Ctrl K";
trigger.querySelector("kbd").textContent = shortcut;
field.placeholder = hint;
const groupTone = new Map(roots.map((route,index) => [
  features.find(entry => entry[0] === route)[1], index + 1,
]));
let opener = trigger;

function render() {
  const words = field.value.normalize("NFKC").toLowerCase().trim().split(/\s+/).filter(Boolean);
  const current = location.hash.slice(1) || roots[0];
  const matches = [];
  for (const [route, title, parent, purpose, synonyms] of features) {
    const main = roots.includes(route);
    if (!words.length && !main) continue;
    const corpus = [route, title, parent, purpose, synonyms].join(" ").normalize("NFKC").toLowerCase();
    if (!words.every(word => corpus.includes(word))) continue;
    const ranking = words.reduce((sum, word) => sum + (title === word ? 3 : title.includes(word) ? 2 : 0), 0);
    matches.push({route, title, parent, purpose, main, ranking});
  }
  matches.sort((a, b) => b.ranking - a.ranking);
  count.textContent = !words.length ? "主要入口" : matches.length ? `找到 ${matches.length} 项` : "没有匹配项，可以换一个词试试。";
  results.replaceChildren();
  for (const item of matches) {
    const target = destination(item.route, location.hash, item.parent);
    const link = document.createElement("a");
    link.className = "finder-link";
    link.href = item.route.startsWith("/") ? item.route : "#" + target.hash;
    const isCurrent = target.hash === current;
    if (isCurrent) link.setAttribute("aria-current", "page");
    const heading = item.main ? item.title : item.parent.split(" › ")[0];
    const icon = document.createElement("span");
    icon.setAttribute("aria-hidden","true");
    icon.className = "finder-symbol finder-tone-" + (groupTone.get(heading) || 0);
    icon.innerHTML = item.main
      ? '<svg viewBox="0 0 24 24"><path d="M3 7V5.5A1.5 1.5 0 0 1 4.5 4h5L12 7h7.5A1.5 1.5 0 0 1 21 8.5v10a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18.5V7Z"/></svg>'
      : '<svg viewBox="0 0 24 24"><path d="M6 4v8a3 3 0 0 0 3 3h10m-4-4 4 4-4 4"/></svg>';
    const text = document.createElement("span");
    const title = document.createElement("strong");
    title.textContent = item.title;
    const description = document.createElement("small");
    description.textContent = target.path || item.purpose;
    text.append(title,description);
    const action = document.createElement("span");
    action.className = "finder-go";
    action.setAttribute("aria-hidden","true");
    action.textContent = isCurrent ? "当前" : "›";
    link.append(icon,text,action);
    results.append(link);
  }
}

function openFinder() {
  if (dialog.open) return field.focus();
  opener = document.activeElement instanceof HTMLElement ? document.activeElement : trigger;
  field.value = "";
  render();
  dialog.showModal();
  field.focus();
}

trigger.addEventListener("click", openFinder);
dialog.querySelector(".finder-close").addEventListener("click", () => dialog.close());
dialog.addEventListener("click", event => {
  if (event.target !== dialog) return;
  const bounds = dialog.getBoundingClientRect();
  if (event.clientX < bounds.left || event.clientX > bounds.right ||
      event.clientY < bounds.top || event.clientY > bounds.bottom) dialog.close();
});
dialog.addEventListener("close", () => { if (opener.isConnected) opener.focus({preventScroll:true}); });
results.addEventListener("click", event => {
  if (event.target.closest("a")) {
    opener = document.querySelector("main");
    if (!opener.hasAttribute("tabindex")) opener.tabIndex = -1;
    dialog.close();
  }
});
field.addEventListener("input", render);
dialog.addEventListener("keydown", event => {
  if (event.isComposing || event.keyCode === 229) return;
  if (event.key === "Escape") {
    event.preventDefault();
    dialog.close();
    return;
  }
  const links = Array.from(results.children);
  if (event.key === "Enter" && event.target === field && links.length) {
    event.preventDefault();
    links[0].click();
    return;
  }
  if (!links.length || !["ArrowDown","ArrowUp"].includes(event.key)) return;
  event.preventDefault();
  const previous = links.indexOf(document.activeElement);
  const next = event.key === "ArrowDown" ? (previous + 1) % links.length :
      (previous <= 0 ? links.length - 1 : previous - 1);
  links[next].focus();
});
document.addEventListener("keydown", event => {
  if (!event.defaultPrevented && !event.isComposing && (event.ctrlKey || event.metaKey) &&
      !event.shiftKey && !event.altKey && event.key.toLowerCase() === "k" &&
      !document.querySelector("dialog[open]:not(.feature-finder)")) {
    event.preventDefault();
    openFinder();
  }
});
