(function () {
  "use strict";
  const search = document.getElementById("submission-search");
  const rows = Array.from(document.querySelectorAll("#submission-table tbody tr"));
  if (!search) return;
  search.addEventListener("input", () => {
    const query = search.value.trim().toLowerCase();
    rows.forEach((row) => {
      row.hidden = query && !(row.dataset.search || "").includes(query);
    });
  });
})();
