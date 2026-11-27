(function () {
  "use strict";

  var GRADE = document.getElementById("grade");
  var FILTROS = document.getElementById("filtros");
  var VAZIO = document.getElementById("vazio");
  var ATUALIZADO = document.getElementById("atualizado");
  var VIP = document.getElementById("link-vip");
  var categoriaAtiva = "todos";

  var ROTULOS = {
    "casa-cozinha": "Casa & Cozinha",
    "moda-feminina": "Moda Feminina",
    "beleza-organizacao": "Beleza & Organização"
  };

  function formatarPreco(n) {
    if (typeof n !== "number") return "";
    return n.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
  }

  function escapeHtml(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function cardHtml(p) {
    var preco = p.faixa_preco || formatarPreco(p.preco);
    var de = p.preco_de ? '<span class="preco-de">' + escapeHtml(formatarPreco(p.preco_de)) + "</span>" : "";
    return (
      '<article class="card" data-categoria="' + escapeHtml(p.categoria) + '" data-id="' + escapeHtml(p.id) + '">' +
        '<div class="card-foto"><img src="' + escapeHtml(p.imagem) + '" alt="' + escapeHtml(p.titulo) + '" width="800" height="800" loading="lazy"></div>' +
        '<div class="card-corpo">' +
          '<span class="cat-tag">' + escapeHtml(ROTULOS[p.categoria] || p.categoria) + "</span>" +
          "<h3>" + escapeHtml(p.titulo) + "</h3>" +
          '<p class="resumo">' + escapeHtml(p.resumo) + "</p>" +
          '<div class="preco"><span class="preco-atual">' + escapeHtml(preco) + "</span>" + de + "</div>" +
          '<a class="btn-shopee" href="' + escapeHtml(p.link_afiliado) + '" target="_blank" rel="sponsored nofollow noopener" data-cta="shopee" data-produto="' + escapeHtml(p.id) + '">Ver oferta na Shopee</a>' +
        "</div>" +
      "</article>"
    );
  }

  function aplicarFiltro() {
    var cards = GRADE.querySelectorAll(".card");
    var visiveis = 0;
    cards.forEach(function (card) {
      var ok = categoriaAtiva === "todos" || card.getAttribute("data-categoria") === categoriaAtiva;
      card.style.display = ok ? "" : "none";
      if (ok) visiveis += 1;
    });
    if (VAZIO) VAZIO.style.display = visiveis ? "none" : "block";
    if (FILTROS) {
      FILTROS.querySelectorAll(".filtro").forEach(function (btn) {
        btn.setAttribute("aria-pressed", btn.getAttribute("data-categoria") === categoriaAtiva ? "true" : "false");
      });
    }
  }

  function registrarCliqueShopee(produtoId) {
    try {
      var chave = "vitrine_cliques_shopee";
      var dados = JSON.parse(localStorage.getItem(chave) || "{}");
      dados.total = (dados.total || 0) + 1;
      dados[produtoId] = (dados[produtoId] || 0) + 1;
      dados.ultimo = new Date().toISOString();
      localStorage.setItem(chave, JSON.stringify(dados));
    } catch (e) {}

    /*
     * Gancho de conversão do Google Ads.
     * Quando a tag estiver ativa, troque AW-XXXXXXXXX e o rótulo da conversão,
     * e descomente o bloco abaixo.
     *
     * if (typeof gtag === "function") {
     *   gtag("event", "conversion", {
     *     send_to: "AW-XXXXXXXXX/YYYYYYYY",
     *     event_callback: function () {}
     *   });
     * }
     */
  }

  document.addEventListener("click", function (ev) {
    var a = ev.target.closest && ev.target.closest("[data-cta='shopee']");
    if (!a) return;
    registrarCliqueShopee(a.getAttribute("data-produto") || "desconhecido");
  });

  if (FILTROS) {
    FILTROS.addEventListener("click", function (ev) {
      var btn = ev.target.closest(".filtro");
      if (!btn) return;
      categoriaAtiva = btn.getAttribute("data-categoria") || "todos";
      aplicarFiltro();
    });
  }

  fetch("produtos.json", { cache: "no-store" })
    .then(function (r) { return r.ok ? r.json() : Promise.reject(); })
    .then(function (data) {
      if (data.grupo_vip_whatsapp && VIP) {
        VIP.href = data.grupo_vip_whatsapp;
      }
      if (data.atualizado_em && ATUALIZADO) {
        var d = new Date(data.atualizado_em);
        if (!isNaN(d)) {
          ATUALIZADO.textContent = "Curadoria atualizada em " + d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric" }) + ".";
        }
      }
      if (data.produtos && data.produtos.length && GRADE) {
        GRADE.innerHTML = data.produtos.map(cardHtml).join("");
        aplicarFiltro();
      }
    })
    .catch(function () {
      aplicarFiltro();
    });
})();
