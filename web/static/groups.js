"use strict";

const dialogSupported = typeof HTMLDialogElement !== "undefined"
  && typeof HTMLDialogElement.prototype.showModal === "function";

if (dialogSupported) {
  for (const wrapper of document.querySelectorAll("[data-form-dialog]")) {
    const dialog = document.createElement("dialog");
    const title = document.createElement("h2");
    const heading = document.createElement("div");
    const close = document.createElement("button");
    dialog.id = wrapper.dataset.formDialog;
    dialog.className = "group-dialog form-dialog";
    dialog.setAttribute("closedby", "any");
    dialog.setAttribute("aria-labelledby", dialog.id + "-title");
    title.id = dialog.id + "-title";
    title.textContent = wrapper.dataset.dialogTitle;
    heading.className = "dialogHead";
    close.type = "button";
    close.className = "group-icon";
    close.dataset.closeDialog = "";
    close.setAttribute("aria-label", "Close");
    close.textContent = "×";
    heading.append(title, close);
    const form = wrapper.querySelector("form");
    dialog.append(heading, form);
    wrapper.replaceWith(dialog);
  }

  for (const trigger of document.querySelectorAll("[data-open-dialog][hidden]")) {
    if (document.getElementById(trigger.dataset.openDialog)) trigger.hidden = false;
  }
  for (const fallback of document.querySelectorAll("[data-manage-fallback]")) {
    fallback.hidden = true;
  }
}

for (const button of document.querySelectorAll("[data-copy-invite][hidden]")) {
  button.hidden = false;
}

for (const card of document.querySelectorAll("[data-rename-card]")) {
  const title = card.querySelector("h2");
  const edit = card.querySelector("[data-rename]");
  const details = card.querySelector("[data-rename-fallback]");
  const form = details.querySelector("form");
  const name = form.elements.namedItem("name");
  const cancel = form.querySelector("[data-cancel-rename]");
  form.hidden = true;
  details.replaceWith(form);
  edit.hidden = cancel.hidden = false;

  edit.addEventListener("click", () => {
    title.hidden = edit.hidden = true;
    form.hidden = false;
    name.select();
  });
  const stopEditing = () => {
    name.value = name.defaultValue;
    form.hidden = true;
    title.hidden = edit.hidden = false;
    edit.focus();
  };
  cancel.addEventListener("click", stopEditing);
  form.addEventListener("keydown", event => {
    if (event.key === "Escape") stopEditing();
  });
}

async function copyInvite(button) {
  const container = button.closest(".group-card-actions, .group-dialog");
  const status = container.querySelector("[data-copy-status]");
  const value = button.dataset.copyInvite;
  const label = button.classList.contains("copyLink") ? "link" : "code";
  status.replaceChildren();
  status.classList.remove("group-sr");
  try {
    await navigator.clipboard.writeText(value);
    status.classList.add("group-sr");
    status.textContent = "Invite " + label + " copied";
    button.classList.add("copied");
    clearTimeout(button.copyFeedback);
    button.copyFeedback = setTimeout(() => button.classList.remove("copied"), 1600);
  } catch {
    const input = document.createElement("input");
    input.type = "text";
    input.readOnly = true;
    input.value = value;
    input.setAttribute("aria-label", "Invite " + label);
    status.append("Copy this invite " + label + ":", input);
    input.select();
  }
}

document.addEventListener("click", event => {
  const opener = event.target.closest("[data-open-dialog]");
  if (opener && dialogSupported) {
    const dialog = document.getElementById(opener.dataset.openDialog);
    if (dialog instanceof HTMLDialogElement) {
      event.preventDefault();
      dialog.showModal();
      if (dialog.classList.contains("form-dialog")) {
        dialog.querySelector("input:not([type=hidden])").focus();
      }
    }
    return;
  }

  const close = event.target.closest("[data-close-dialog]");
  if (close) {
    close.closest("dialog").close();
    return;
  }

  const copy = event.target.closest("[data-copy-invite]");
  if (copy) {
    copyInvite(copy);
    return;
  }

  const remove = event.target.closest("[data-confirm-member]");
  if (!remove) return;
  const dialog = remove.closest("dialog");
  const view = dialog.querySelector("[data-members-view]");
  const confirmation = dialog.querySelector("[data-member-confirmation]");
  if (!confirmation) return;
  event.preventDefault();
  const cancel = confirmation.querySelector("[data-cancel-confirmation]");
  const reset = () => {
    confirmation.hidden = true;
    view.hidden = false;
    dialog.setAttribute("aria-labelledby", dialog.id + "-title");
    dialog.removeEventListener("cancel", abort);
    dialog.removeEventListener("close", reset);
    cancel.removeEventListener("click", reset);
    remove.focus();
  };
  function abort(event) {
    event.preventDefault();
    reset();
  }
  const title = confirmation.querySelector("[data-confirm-title]");
  title.id = dialog.id + "-confirm-title";
  title.textContent = "Remove " + remove.dataset.confirmMember + "?";
  dialog.setAttribute("aria-labelledby", title.id);
  confirmation.action = remove.href;
  view.hidden = true;
  confirmation.hidden = false;
  cancel.focus();
  cancel.addEventListener("click", reset);
  dialog.addEventListener("cancel", abort);
  dialog.addEventListener("close", reset);
});
