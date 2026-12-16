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

  const notice = document.querySelector("#exclusion");
  notice.hidden = count === members.length || method.value === "equal";
  notice.textContent = method.value === "shares"
    ? "Only selected people split the full bill. Their shares will be recalculated."
    : "Excluded values won’t count. Check the remaining total before saving.";

  // Excluded drafts survive re-selection here but never leave the browser.
  for (const field of form.querySelectorAll("[data-mode]")) {
    const person = field.closest(".person");
    const excluded = person && !person.querySelector("input[type=checkbox]").checked;
    if (person) field.querySelector("input").disabled = excluded;
    field.hidden = field.dataset.mode !== method.value || Boolean(excluded);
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
  button.textContent = "Saving…";
});

window.addEventListener("pageshow", (event) => {
  if (event.persisted) window.location.replace(location.pathname);
});
