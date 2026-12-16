const amount = document.querySelector("#amount");
const form = amount.form;
const button = form.querySelector("button");

const payer = form.elements.payer_id;
const day = form.elements.expense_date;
const method = form.elements.split_type;
const members = form.querySelectorAll('[name="participant_ids"]');
const now = new Date();
const today = new Date(now.getTime() - now.getTimezoneOffset() * 60000)
  .toISOString().slice(0, 10);
if (day.hasAttribute("data-local-today")) day.value = today;

function updateSummary() {
  const count = [...members].filter(member => member.checked).length;
  const who = count === members.length ? "Everyone" : count + " of " + members.length;
  const when = day.value === today ? "Today" : day.value.replaceAll("-", "\u2011") || "Choose a date";
  const split = method.value === "equal" ? who + " equally" :
    who + " · " + method.selectedOptions[0].text;
  document.querySelector("#terms").textContent =
    payer.selectedOptions[0].text + " paid · " + split + " · " + when;

  // Keep hidden drafts in the form for switching methods and validation errors.
  for (const field of form.querySelectorAll("[data-mode]")) {
    const person = field.closest(".person");
    field.hidden = field.dataset.mode !== method.value ||
      (person !== null && !person.querySelector("input[type=checkbox]").checked);
  }
}

method.addEventListener("change", () => {
  const warning = document.querySelector(".entry [role=alert]");
  if (warning && !button.disabled) warning.hidden = true;
});
form.addEventListener("change", updateSummary);
updateSummary();

amount.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.isComposing) {
    event.preventDefault();
    if (amount.reportValidity()) form.elements.description.focus();
  }
});

form.addEventListener("submit", (event) => {
  if (button.disabled) {
    event.preventDefault();
    return;
  }
  button.disabled = true;
  button.textContent = "Adding…";
});

window.addEventListener("pageshow", (event) => {
  if (event.persisted) window.location.replace(location.pathname);
});
