/* Avisa a equipe, sem recarregar a página, quando chega pré-matrícula/rematrícula nova. */
(function () {
  var area = document.getElementById("avisos-equipe");
  if (!area || !window.bootstrap) return;
  var anterior = parseInt(area.dataset.inicial, 10) || 0;
  var link = area.dataset.url.replace("novas.json", "") + "?status=recebida";

  function aviso(texto) {
    var el = document.createElement("div");
    el.className = "toast align-items-center text-bg-primary border-0";
    el.setAttribute("role", "alert");
    el.setAttribute("aria-live", "assertive");
    var corpo = document.createElement("div");
    corpo.className = "d-flex";
    var msg = document.createElement("div");
    msg.className = "toast-body";
    var a = document.createElement("a");
    a.href = link;
    a.className = "text-white fw-bold";
    a.textContent = texto;
    msg.appendChild(a);
    var fechar = document.createElement("button");
    fechar.type = "button";
    fechar.className = "btn-close btn-close-white me-2 m-auto";
    fechar.setAttribute("data-bs-dismiss", "toast");
    fechar.setAttribute("aria-label", "Fechar");
    corpo.appendChild(msg);
    corpo.appendChild(fechar);
    el.appendChild(corpo);
    area.appendChild(el);
    var t = new bootstrap.Toast(el, { autohide: false });
    el.addEventListener("hidden.bs.toast", function () { el.remove(); });
    t.show();
  }

  function selo(n) {
    var s = document.getElementById("selo-pre-novas");
    if (s) { s.textContent = n; s.hidden = n === 0; }
  }

  // Ao entrar (uma vez por sessão do navegador), lembra do que está esperando.
  var chave = "avisoPreMatricula";
  try {
    if (anterior > 0 && !sessionStorage.getItem(chave)) {
      aviso(anterior === 1 ? "1 solicitação de matrícula aguardando análise" : anterior + " solicitações de matrícula aguardando análise");
      sessionStorage.setItem(chave, "1");
    }
  } catch (e) {}

  function consultar() {
    if (document.hidden) return;
    fetch(area.dataset.url, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d) return;
        if (d.recebidas > anterior) {
          var novas = d.recebidas - anterior;
          aviso(novas === 1 ? "Nova solicitação de matrícula recebida!" : novas + " novas solicitações de matrícula recebidas!");
        }
        anterior = d.recebidas;
        selo(d.recebidas);
      })
      .catch(function () {});
  }
  setInterval(consultar, 60000);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) consultar(); });
})();
