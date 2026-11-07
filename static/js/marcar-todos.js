document.addEventListener("DOMContentLoaded", function () {
  var todos = document.getElementById("marcar-todos");
  if (!todos) return;
  todos.addEventListener("change", function () {
    document.querySelectorAll(".marcar-aluno").forEach(function (c) { c.checked = todos.checked; });
  });
});
