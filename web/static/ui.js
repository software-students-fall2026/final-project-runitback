"use strict";

// Reuse authenticated views. Only import the current group's rendered fragments.
async function readPage(url) {
  const response = await fetch(url, {
    mode: "same-origin",
    redirect: "error",
    cache: "no-store",
  });
  if (!response.ok) throw new Error("Page unavailable");
  return new DOMParser().parseFromString(await response.text(), "text/html");
}

async function populateGroups(menu, group) {
  const manage = menu.querySelector("a");
  const count = group.querySelector(".memberCount");
  const { currentGroup, currentTab } = group.dataset;
  try {
    const page = await readPage(manage.href);
    const items = page.querySelectorAll("article[data-group-id]");
    const current = [...items].find(
      (item) => item.dataset.groupId === currentGroup,
    );
    if (!current) throw new Error("Group unavailable");
    for (const item of items) {
      const link = document.createElement("a");
      link.className = "groupOption";
      link.href = item.dataset[currentTab + "Url"];
      link.textContent = item.dataset.groupName;
      link.setAttribute("aria-label", link.textContent);
      link.dataset.initial =
        Array.from(link.textContent)[0]?.toUpperCase() || "";
      if (item === current) {
        link.setAttribute("aria-current", "true");
        link.onclick = (event) => {
          event.preventDefault();
          if (menu.popover) menu.hidePopover();
        };
      }
      menu.append(link);
    }
    const roster = current.querySelector("dialog");
    if (count && roster) {
      const dialog = document.importNode(roster, true);
      dialog.querySelector(".leave")?.remove();
      document.body.append(dialog);
      count.dataset.openDialog = dialog.id;
      count.setAttribute("aria-haspopup", "dialog");
    }
    const active = menu.querySelector("[aria-current]");
    menu.scrollTop = Math.max(
      0,
      active.offsetTop + active.offsetHeight - menu.clientHeight + 8,
    );
  } catch {
    const retry = document.createElement("a");
    retry.href = manage.href;
    retry.className = "groupOption";
    retry.textContent = "Reload groups";
    menu.append(retry);
  }
}

function setupWorkspace(group) {
  const title = group.querySelector("h1");
  const name = title.textContent;
  const menu = document.getElementById("group-switcher");
  const trigger = document.createElement("button");
  trigger.type = "button";
  trigger.className = "switchGroup";
  trigger.setAttribute("aria-label", "Switch group, " + name);
  trigger.innerHTML =
    '<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>';
  trigger.prepend(name);
  const desktop = matchMedia("(min-width:1080px)");
  function positionGroups() {
    menu.removeAttribute("style");
    const compact = !desktop.matches;
    menu.hidden = compact && !("popover" in menu);
    menu.popover = compact ? "auto" : null;
    trigger.popoverTargetElement = compact ? menu : null;
    title.replaceChildren(compact && !menu.hidden ? trigger : name);
  }
  positionGroups();
  desktop.addEventListener("change", positionGroups);
  menu.addEventListener("beforetoggle", (event) => {
    if (event.newState !== "open") return;
    const rect = trigger.getBoundingClientRect();
    menu.style.left =
      Math.max(
        8,
        Math.min(rect.left, document.documentElement.clientWidth - 288),
      ) + "px";
    menu.style.top = rect.bottom + 6 + "px";
    menu.style.maxHeight = Math.max(100, innerHeight - rect.bottom - 18) + "px";
  });
  populateGroups(menu, group);
}

async function showBalance(slot) {
  const url = slot.dataset.expenseBalanceUrl;
  try {
    const page = await readPage(url);
    const hero = page.querySelector(".hero");
    if (hero) slot.replaceChildren(hero);
    else slot.hidden = true;
  } catch {
    const link = document.createElement("a");
    link.href = url;
    link.textContent = "Check balances";
    slot.replaceChildren(link);
  }
}

function setupScroll() {
  const more = document.createElement("button");
  more.type = "button";
  more.className = "scrollMore";
  more.setAttribute("aria-label", "Scroll down");
  more.innerHTML =
    '<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M12 4v16m-7-7 7 7 7-7"/></svg>';
  document.body.append(more);
  const root = document.documentElement;
  const content = document.querySelector("main") || document.body;
  const update = () => {
    const remaining =
      content.getBoundingClientRect().bottom - root.clientHeight;
    // The hint must never intercept a tap intended for a form action.
    const overControl =
      remaining > 2 &&
      root.clientWidth <= 760 &&
      [10, 29, 49].some((offset) =>
        document
          .elementsFromPoint(root.clientWidth / 2, root.clientHeight - offset)
          .some((node) => {
            const control = node.closest("button, a, input, select, textarea");
            return control && control !== more;
          }),
      );
    more.hidden = remaining <= 2 || overControl;
  };
  more.onclick = () =>
    scrollBy({
      top: root.clientHeight * 0.75,
      behavior: matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "instant"
        : "smooth",
    });
  addEventListener("scroll", update, { passive: true });
  addEventListener("resize", update);
  new ResizeObserver(update).observe(document.body);
  update();
}

const currentGroupHeader = document.querySelector("[data-current-group]");
if (currentGroupHeader) setupWorkspace(currentGroupHeader);
const balanceSlot = document.querySelector("[data-expense-balance-url]");
if (balanceSlot && !balanceSlot.closest("[hidden]")) showBalance(balanceSlot);
setupScroll();
