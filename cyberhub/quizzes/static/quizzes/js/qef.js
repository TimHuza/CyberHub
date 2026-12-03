// QEF page behaviour: table search and re-opening the Create Quiz pop-up.

// Re-open the pop-up when the server sent the form back with errors.
const createModal = document.getElementById("create-quiz-modal");
if (createModal && createModal.dataset.openOnLoad === "true") {
  bootstrap.Modal.getOrCreateInstance(createModal).show();
}

// Disable a pop-up's submit button (Create, Import) after the first click, so a double-click
// can't send the form twice. (The server also handles that case; this just avoids the confusing error.)
document.querySelectorAll("form.qef-modal").forEach((form) => {
  const submitButton = form.querySelector('button[type="submit"]');
  form.addEventListener("submit", () => {
    submitButton.disabled = true;
  });
  // Coming back with the browser's Back button can restore the disabled state; turn it on again.
  window.addEventListener("pageshow", () => {
    submitButton.disabled = false;
  });
});

// Fill the shared Delete pop-up with the row that opened it: where to send the form, and the name to show.
const deleteModal = document.getElementById("delete-quiz-modal");
if (deleteModal) {
  deleteModal.addEventListener("show.bs.modal", (event) => {
    const button = event.relatedTarget;
    deleteModal.querySelector("form").action = button.dataset.deleteUrl;
    // textContent (not innerHTML), so a quiz name can never become HTML.
    deleteModal.querySelector("[data-quiz-name]").textContent = button.dataset.quizName;
  });
}

// Hide table rows whose name doesn't contain the search text. Runs only in the browser.
const searchInput = document.getElementById("qef-search");
const noMatchRow = document.getElementById("qef-no-match");
if (searchInput) {
  const rows = document.querySelectorAll("tr[data-name]");
  searchInput.addEventListener("input", () => {
    const query = searchInput.value.trim().toLowerCase();
    let shown = 0;
    rows.forEach((row) => {
      const match = row.dataset.name.includes(query);
      row.hidden = !match;
      if (match) shown += 1;
    });
    noMatchRow.hidden = shown > 0 || rows.length === 0;
  });
}
