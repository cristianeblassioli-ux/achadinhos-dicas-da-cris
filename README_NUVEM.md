# Vitrines na nuvem (Northflank) — NUVEM_TAREFAS_LEVES

Branch `nuvem` deste repositório = código + dados do job cron `vitrines` do Northflank (projeto Default, plano grátis).
O site (GitHub Pages) continua no branch `main`. Este branch NÃO vai ao ar.

- `nuvem_runner.py`: orquestra (clona `main`, importa `atualizar_vitrine.py`, troca a coleta pela API da Shopee, roda, publica, guarda histórico).
- `coletor_api.py`: busca `productOfferV2` (Cris = conta dicasdacris; Lya = conta Pérola/cantinho, SEM failover de conta) e aplica os filtros.
- `filtros.json`: filtros e palavras de busca (copiados do PC: infantil, mãe e filha, masculino, pet, marca/cópia, proibidos, preço, nota, vendas).
- `atualizar_vitrine.py`: cópia da seleção/publicação do PC (mesmas cotas, resumo com o tipo da roupa, nunca "peça").
- `dados/historico_pool*.json`: histórico das escolhas; `dados/ultimo_run.json`: marcador do último run (o CHEFE lê).

Modo: variável `MODO` do job = `dry` (só mostra) ou `publicar`. Agenda: 08:15 (America/Sao_Paulo), depois da tarefa do PC das 08:00.
Segredos ficam só no ambiente do job (Shopee APPID/SECRET CRIS e CANTINHO; VITRINE_DEPLOY_KEY_B64). Nunca no código.
