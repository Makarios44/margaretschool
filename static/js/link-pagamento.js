// Na página pública do link de pagamento: consulta de tempos em tempos e recarrega quando o PIX for pago.
(function () {
  var caixa = document.getElementById("aguardando-pix");
  if (!caixa || !window.fetch) return;
  var tentativas = 0;
  var relogio = setInterval(function () {
    tentativas += 1;
    if (tentativas > 240) { clearInterval(relogio); return; }  // para depois de ~20 minutos
    fetch(caixa.dataset.status, { cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (d) { if (d.status !== "aberto") { clearInterval(relogio); location.reload(); } })
      .catch(function () {});
  }, 5000);
})();
