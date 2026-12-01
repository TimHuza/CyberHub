// QEF page behaviour: table search and re-opening the Create Quiz pop-up.

// Re-open the pop-up when the server sent the form back with errors.
const createModal = document.getElementById("create-quiz-modal");
if (createModal && createModal.dataset.openOnLoad === "true") {
  bootstrap.Modal.getOrCreateInstance(createModal).show();
}

// Disable Create after the first click so a double-click can't send the form twice.
// (The server also handles that case; this just avoids the confusing error.)
const createForm = createModal ? createModal.querySelector("form") : null;
if (createForm) {
  const submitButton = createForm.querySelector('button[type="submit"]');
  createForm.addEventListener("submit", () => {
    submitButton.disabled = true;
  });
  // Coming back with the browser's Back button can restore the disabled state; turn it on again.
  window.addEventListener("pageshow", () => {
    submitButton.disabled = false;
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
