/* Matrícula online em etapas. Sem JavaScript o formulário continua funcionando (tudo numa página só). */
(function () {
  var form = document.getElementById("matricula-form");
  if (!form) return;
  var etapas = Array.prototype.slice.call(form.querySelectorAll(".wiz-step"));
  var topo = document.getElementById("wiz-topo");
  var barra = document.getElementById("wiz-barra");
  var rotuloPasso = document.getElementById("wiz-passo");
  var rotuloNome = document.getElementById("wiz-nome");
  var btnVoltar = document.getElementById("wiz-voltar");
  var btnProximo = document.getElementById("wiz-proximo");
  var btnEnviar = document.getElementById("wiz-enviar");
  var atual = 0;
  var chaveRascunho = "matricula-" + (form.dataset.chave || "");

  /* ---------- máscaras ---------- */
  function digitos(v) { return (v || "").replace(/\D/g, ""); }
  var mascaras = {
    cpf: function (v) {
      var d = digitos(v).slice(0, 11);
      return d.replace(/^(\d{3})(\d)/, "$1.$2").replace(/^(\d{3})\.(\d{3})(\d)/, "$1.$2.$3").replace(/\.(\d{3})(\d)/, ".$1-$2");
    },
    telefone: function (v) {
      var d = digitos(v).slice(0, 11);
      if (d.length <= 2) return d ? "(" + d : "";
      if (d.length <= 6) return "(" + d.slice(0, 2) + ") " + d.slice(2);
      if (d.length <= 10) return "(" + d.slice(0, 2) + ") " + d.slice(2, 6) + "-" + d.slice(6);
      return "(" + d.slice(0, 2) + ") " + d.slice(2, 7) + "-" + d.slice(7);
    },
    cep: function (v) {
      var d = digitos(v).slice(0, 8);
      return d.length > 5 ? d.slice(0, 5) + "-" + d.slice(5) : d;
    }
  };
  form.querySelectorAll("[data-mascara]").forEach(function (el) {
    var f = mascaras[el.dataset.mascara];
    el.addEventListener("input", function () { el.value = f(el.value); });
    if (el.value) el.value = f(el.value);
  });

  /* ---------- validação ---------- */
  function cpfValido(v) {
    var d = digitos(v);
    if (d.length !== 11 || /^(\d)\1{10}$/.test(d)) return false;
    for (var t = 9; t < 11; t++) {
      var soma = 0;
      for (var i = 0; i < t; i++) soma += parseInt(d[i], 10) * (t + 1 - i);
      if (((soma * 10) % 11) % 10 !== parseInt(d[t], 10)) return false;
    }
    return true;
  }
  function telefoneValido(v) {
    var d = digitos(v);
    if (d.length === 12 || d.length === 13) { if (d.slice(0, 2) === "55") d = d.slice(2); }
    return (d.length === 10 || (d.length === 11 && d[2] === "9")) && d[0] !== "0";
  }
  function mensagem(el) {
    if (el.type === "radio") {
      var grupo = form.querySelectorAll('input[name="' + el.name + '"]');
      var marcado = Array.prototype.some.call(grupo, function (r) { return r.checked; });
      return marcado ? "" : "Escolha uma opção.";
    }
    if (el.type === "checkbox") return (el.required && !el.checked) ? "Marque esta caixa para continuar." : "";
    var v = (el.value || "").trim();
    if (el.name === "alergias") {
      var sim = form.querySelector('input[name="tem_cuidados"][value="sim"]');
      var outro = form.querySelector('[name="observacoes_cuidado"]');
      if (sim && sim.checked && !v && !(outro && outro.value.trim())) return "Conte qual é a alergia, restrição ou cuidado.";
    }
    if (el.required && !v) return "Preencha este campo.";
    if (!v) return "";
    if (el.dataset.mascara === "cpf" && !cpfValido(v)) return "CPF inválido. Confira os 11 números.";
    if (el.dataset.mascara === "telefone" && !telefoneValido(v)) return "Digite com DDD, por exemplo (84) 99999-9999.";
    if (el.type === "email" && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v)) return "Digite um e-mail válido, como nome@email.com.";
    if ((el.name === "nome_crianca" || el.name === "nome_responsavel") && v.split(/\s+/).length < 2) return "Digite o nome e o sobrenome.";
    if (el.type === "date") {
      var data = new Date(v + "T00:00:00"), hoje = new Date();
      if (isNaN(data)) return "Data inválida.";
      if (data > hoje) return "A data não pode estar no futuro.";
      if (data.getFullYear() < hoje.getFullYear() - 18) return "Confira o ano de nascimento.";
    }
    return "";
  }
  function marcar(el, texto) {
    var alvo = el.type === "radio" ? el.closest(".col-12") : el.parentElement;
    if (!alvo) return;
    alvo.querySelectorAll(".js-erro").forEach(function (n) { n.remove(); });
    if (el.type !== "radio") el.classList.toggle("is-invalid", !!texto);
    if (texto) {
      var d = document.createElement("div");
      d.className = "invalid-feedback d-block js-erro";
      d.textContent = texto;
      (el.type === "radio" ? alvo : el.closest(".form-check") || el).insertAdjacentElement(el.type === "radio" ? "beforeend" : "afterend", d);
    }
  }
  function validarEtapa(i) {
    var primeiro = null;
    var vistos = {};
    etapas[i].querySelectorAll("input, select, textarea").forEach(function (el) {
      if (el.disabled || el.type === "hidden" || el.closest("[hidden]")) return;
      if (el.type === "radio") { if (vistos[el.name]) return; vistos[el.name] = true; }
      var texto = mensagem(el);
      marcar(el, texto);
      if (texto && !primeiro) primeiro = el;
    });
    if (primeiro) {
      primeiro.scrollIntoView({ block: "center", behavior: "smooth" });
      try { primeiro.focus({ preventScroll: true }); } catch (e) {}
    }
    return !primeiro;
  }
  form.addEventListener("blur", function (e) {
    var el = e.target;
    if (!el.matches || !el.matches("input:not([type=radio]):not([type=checkbox]), select, textarea")) return;
    if (el.value.trim() || el.classList.contains("is-invalid")) marcar(el, mensagem(el));
  }, true);
  form.addEventListener("input", function (e) {
    if (e.target.classList && e.target.classList.contains("is-invalid")) marcar(e.target, mensagem(e.target));
  });

  /* ---------- saúde: mostra os detalhes só quando precisa ---------- */
  var blocoCuidados = document.getElementById("bloco-cuidados");
  function atualizarCuidados() {
    var sim = form.querySelector('input[name="tem_cuidados"][value="sim"]');
    blocoCuidados.hidden = !(sim && sim.checked);
  }
  form.querySelectorAll('input[name="tem_cuidados"]').forEach(function (r) { r.addEventListener("change", atualizarCuidados); });
  atualizarCuidados();

  /* ---------- CEP: preenche o endereço ---------- */
  var cep = form.querySelector('[name="cep"]');
  if (cep && window.fetch) {
    cep.addEventListener("input", function () {
      var d = digitos(cep.value);
      if (d.length !== 8) return;
      fetch("https://viacep.com.br/ws/" + d + "/json/")
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (j) {
          if (!j || j.erro) return;
          function pôr(nome, valor) {
            var campo = form.querySelector('[name="' + nome + '"]');
            if (campo && valor && !campo.value.trim()) { campo.value = valor; campo.dispatchEvent(new Event("input", { bubbles: true })); }
          }
          pôr("endereco", j.logradouro ? j.logradouro + ", " : "");
          pôr("bairro", j.bairro);
          pôr("cidade", j.localidade);
          var end = form.querySelector('[name="endereco"]');
          if (end && /,\s*$/.test(end.value)) { end.focus(); var n = end.value.length; end.setSelectionRange(n, n); }
        })
        .catch(function () {});
    });
  }

  /* ---------- arquivos: confere tamanho antes de enviar ---------- */
  form.querySelectorAll('input[type="file"]').forEach(function (campo) {
    campo.addEventListener("change", function () {
      var aviso = campo.parentNode.querySelector(".aviso-arquivo");
      if (aviso) aviso.remove();
      var grande = Array.prototype.some.call(campo.files, function (f) { return f.size > 8 * 1024 * 1024; });
      if (campo.files.length > 3 || grande) {
        var d = document.createElement("div");
        d.className = "invalid-feedback d-block aviso-arquivo";
        d.textContent = campo.files.length > 3 ? "Escolha no máximo 3 arquivos." : "Algum arquivo passa de 8 MB. Tire a foto em resolução menor ou envie em PDF.";
        campo.parentNode.appendChild(d);
        campo.value = "";
      }
    });
  });

  /* ---------- rascunho (some ao fechar a aba) ---------- */
  function salvar() {
    try {
      var dados = {};
      new FormData(form).forEach(function (v, k) { if (k !== "csrfmiddlewaretoken" && typeof v === "string") dados[k] = v; });
      sessionStorage.setItem(chaveRascunho, JSON.stringify(dados));
    } catch (e) {}
  }
  function restaurar() {
    if (form.querySelector(".invalid-feedback") || form.dataset.restaurado) return;
    try {
      var dados = JSON.parse(sessionStorage.getItem(chaveRascunho) || "null");
      if (!dados) return;
      Object.keys(dados).forEach(function (k) {
        var els = form.querySelectorAll('[name="' + k + '"]');
        els.forEach(function (el) {
          if (el.disabled || el.type === "file") return;
          if (el.type === "radio") el.checked = (el.value === dados[k]);
          else if (el.type === "checkbox") el.checked = true;
          else if (!el.value) el.value = dados[k];
        });
      });
      form.querySelectorAll("[data-mascara]").forEach(function (el) { el.dispatchEvent(new Event("input")); });
      atualizarCuidados();
    } catch (e) {}
  }
  form.addEventListener("change", salvar);
  form.addEventListener("input", salvar);
  form.addEventListener("submit", function (e) {
    if (document.documentElement.classList.contains("js-wizard") && !validarEtapa(atual)) { e.preventDefault(); return; }
    try { sessionStorage.removeItem(chaveRascunho); } catch (x) {}
  });

  /* ---------- resumo da revisão ---------- */
  function valorLegivel(el) {
    if (el.type === "file") {
      var nomes = Array.prototype.map.call(el.files || [], function (f) { return f.name; });
      return nomes.length ? nomes.join(", ") : "Não anexado (pode enviar depois pelo mesmo link)";
    }
    if (el.tagName === "SELECT") return el.selectedIndex > 0 || el.value ? el.options[el.selectedIndex].text : "";
    if (el.type === "checkbox") return el.checked ? "Sim" : "Não";
    if (el.type === "date" && /^\d{4}-\d{2}-\d{2}$/.test(el.value)) return el.value.split("-").reverse().join("/");
    return (el.value || "").trim();
  }
  function rotuloDe(el) {
    var l = form.querySelector('label[for="' + el.id + '"]');
    return l ? l.textContent.replace("*", "").trim() : el.name;
  }
  function montarResumo() {
    var caixa = document.getElementById("wiz-resumo");
    caixa.textContent = "";
    etapas.slice(0, -1).forEach(function (etapa, i) {
      var sec = document.createElement("section");
      var h = document.createElement("h3");
      var t = document.createElement("span");
      t.textContent = etapa.dataset.titulo;
      var b = document.createElement("button");
      b.type = "button"; b.className = "btn btn-outline-primary btn-sm"; b.textContent = "Alterar";
      b.addEventListener("click", function () { ir(i); });
      h.appendChild(t); h.appendChild(b); sec.appendChild(h);
      var dl = document.createElement("dl");
      var vistos = {};
      etapa.querySelectorAll("input, select, textarea").forEach(function (el) {
        if (el.type === "hidden" || el.closest("[hidden]") || el.name === "cep") return;
        if (el.type === "radio") {
          if (vistos[el.name]) return; vistos[el.name] = true;
          var marcado = form.querySelector('input[name="' + el.name + '"]:checked');
          add(dl, "Precisa de cuidado especial?", marcado ? (marcado.value === "sim" ? "Sim" : "Não") : "");
          return;
        }
        var valor = valorLegivel(el);
        if (el.type === "checkbox" && !el.checked) return;
        if (!valor) return;
        add(dl, rotuloDe(el), valor);
      });
      sec.appendChild(dl);
      caixa.appendChild(sec);
    });
  }
  function add(dl, rotulo, valor) {
    var dt = document.createElement("dt"); dt.textContent = rotulo;
    var dd = document.createElement("dd"); dd.textContent = valor;
    dl.appendChild(dt); dl.appendChild(dd);
  }

  /* ---------- navegação ---------- */
  function ir(i) {
    atual = Math.max(0, Math.min(etapas.length - 1, i));
    etapas.forEach(function (e, n) { e.classList.toggle("ativo", n === atual); });
    var ultima = atual === etapas.length - 1;
    btnVoltar.hidden = atual === 0;
    btnProximo.hidden = ultima;
    btnEnviar.hidden = !ultima;
    rotuloPasso.textContent = "Passo " + (atual + 1) + " de " + etapas.length;
    rotuloNome.textContent = etapas[atual].dataset.titulo;
    barra.style.width = ((atual + 1) / etapas.length * 100) + "%";
    topo.querySelector(".progress").setAttribute("aria-valuenow", String(Math.round((atual + 1) / etapas.length * 100)));
    if (ultima) montarResumo();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
  btnProximo.addEventListener("click", function () { if (validarEtapa(atual)) ir(atual + 1); });
  btnVoltar.addEventListener("click", function () { ir(atual - 1); });
  form.addEventListener("keydown", function (e) {  // Enter avança em vez de enviar sem querer
    if (e.key === "Enter" && e.target.tagName === "INPUT" && atual < etapas.length - 1 && e.target.type !== "submit") {
      e.preventDefault();
      btnProximo.click();
    }
  });

  document.documentElement.classList.add("js-wizard");
  topo.hidden = false;
  restaurar();
  // Se o servidor devolveu erros, abre a primeira etapa que tem erro.
  var comErro = etapas.findIndex(function (e) { return e.querySelector(".invalid-feedback"); });
  ir(comErro >= 0 ? comErro : 0);
})();
