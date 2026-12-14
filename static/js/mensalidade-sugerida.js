// Ao escolher a turma, sugere a mensalidade da tabela de valores da escola.
// Só troca o valor se o campo estiver vazio, em 0 ou ainda com o último valor sugerido (não apaga o que a secretaria digitou).
(function () {
  var mens = document.getElementById("id_mensalidade");
  var turma = document.getElementById("id_turma");
  if (!mens || !turma || !mens.dataset.valores) return;
  var valores;
  try { valores = JSON.parse(mens.dataset.valores); } catch (e) { return; }
  var ultima = null;
  function numero(v) { return parseFloat(String(v).replace(",", ".")) || 0; }
  turma.addEventListener("change", function () {
    var sugerida = valores[turma.value];
    if (!sugerida) return;
    if (numero(mens.value) === 0 || (ultima !== null && numero(mens.value) === numero(ultima))) {
      mens.value = sugerida;
      ultima = sugerida;
    }
  });
})();
