"use strict";

const amount = document.querySelector(".payment-entry #amount");

if (amount) {
  let suggestedAmount = "";
  for (const option of amount.form.querySelectorAll("input[data-limit]")) {
    const suggestLimit = () => {
      if (!option.checked || (amount.value && amount.value !== suggestedAmount)) return;
      suggestedAmount = option.dataset.limit;
      amount.value = suggestedAmount;
    };
    option.addEventListener("click", suggestLimit);
    option.addEventListener("change", suggestLimit);
  }
}
