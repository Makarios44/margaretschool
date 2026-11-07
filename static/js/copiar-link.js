document.addEventListener("click", function (e) {
  var botao = e.target.closest(".copiar-link");
  if (!botao || !navigator.clipboard) return;
  navigator.clipboard.writeText(botao.dataset.link).then(function () {
    var antes = botao.textContent;
    botao.textContent = "Copiado!";
    setTimeout(function () { botao.textContent = antes; }, 1500);
  });
});
