import { panelSettings, settingsSearch, settingsSearchClear, settingsEmpty } from "./dom.js";

const groups = [...panelSettings.querySelectorAll(".settings-group")];
const initialOpen = new Map(groups.map((group) => [group, group.open]));
const autoOpened = new Set();

function isRowVisible(row) {
  return !row.classList.contains("hidden") && !row.classList.contains("filtered-out");
}

function headingHasRows(heading) {
  let el = heading.nextElementSibling;
  while (el && !el.matches(".settings-sub, .settings-subnested, .settings-section")) {
    if (el.matches(".settings-row") && isRowVisible(el)) return true;
    el = el.nextElementSibling;
  }
  return false;
}

function resetFilter() {
  panelSettings.querySelectorAll(".filtered-out").forEach((el) => el.classList.remove("filtered-out"));
  for (const group of autoOpened) group.open = initialOpen.get(group);
  autoOpened.clear();
  settingsEmpty.classList.add("hidden");
  settingsSearchClear.classList.add("hidden");
}

function applyFilter(rawQuery) {
  const query = rawQuery.trim().toLowerCase();
  if (!query) {
    resetFilter();
    return;
  }

  settingsSearchClear.classList.remove("hidden");
  panelSettings.querySelectorAll(".settings-sub, .settings-subnested").forEach((el) => el.classList.remove("filtered-out"));

  let totalVisible = 0;
  for (const group of groups) {
    const summary = group.querySelector(":scope > summary");
    const groupMatches = !!summary && summary.textContent.toLowerCase().includes(query);
    const rows = [...group.querySelectorAll(".settings-row")];
    let visible = 0;

    for (const row of rows) {
      const match = groupMatches || row.textContent.toLowerCase().includes(query);
      row.classList.toggle("filtered-out", !match);
      if (match) visible += 1;
    }

    for (const heading of group.querySelectorAll(".settings-sub, .settings-subnested")) {
      heading.classList.toggle("filtered-out", !headingHasRows(heading));
    }

    group.classList.toggle("filtered-out", visible === 0);
    if (visible > 0) {
      totalVisible += visible;
      if (!group.open) {
        group.open = true;
        autoOpened.add(group);
      }
    }
  }

  settingsEmpty.classList.toggle("hidden", totalVisible > 0);
}

settingsSearch.addEventListener("input", () => applyFilter(settingsSearch.value));
settingsSearch.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    event.preventDefault();
    settingsSearch.value = "";
    applyFilter("");
  }
});
settingsSearchClear.addEventListener("click", () => {
  settingsSearch.value = "";
  applyFilter("");
  settingsSearch.focus();
});

// Don't reset the search when switching tabs: the user comes back to the same filter.
