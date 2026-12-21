# Margaret School

Site da escola: página inicial, login, painel, **gestão de alunos**, **matrículas/rematrículas**, **controle financeiro**, **documentos escolares**, **calendário escolar** e **pré-matrícula online**.
Django + Bootstrap 5 + JS.

## Rodar localmente

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser # primeiro usuário (direção)
python manage.py runserver
```

Abra http://127.0.0.1:8000/ e rode `python manage.py test` para conferir os testes.

## Primeiros passos

1. Entre como administrador e abra **Administração → Dados da escola** (CNPJ, direção, atos oficiais, multa e juros).
2. Em **Administração → Anos letivos**, crie o ano (marque "Ano atual") e, em **Turmas**, cadastre as turmas (nome, turno, etapa, vagas).
3. Em **Administração → Usuários**, crie as contas e escolha o perfil: *Família/professor* (só painel e calendário),
   *Secretaria* (alunos, matrículas, financeiro, documentos) ou *Administrador* (tudo, inclusive usuários e dados da escola).
   Só a equipe acessa alunos e matrículas; famílias e professores logados veem apenas o painel.
4. No painel: **Alunos → Novo aluno**, depois **Matrículas → Nova matrícula**.

## Rotas

| URL                          | O que é                                           |
|------------------------------|---------------------------------------------------|
| `/`                          | Página principal                                  |
| `/entrar/`, `/sair/`         | Login / logout                                    |
| `/painel/`                   | Painel                                            |
| `/alunos/`                   | Lista, busca e filtros (ano, turma, situação)     |
| `/alunos/novo/`              | Cadastro completo                                 |
| `/alunos/<id>/`              | Ficha do aluno                                    |
| `/matriculas/`               | Lista de matrículas                               |
| `/matriculas/nova/`          | Nova matrícula (aceita `?aluno=&ano=&tipo=`)      |
| `/matriculas/rematriculas/`  | Alunos do ano anterior ainda sem rematrícula      |
| `/matriculas/<id>/`          | Detalhe, valores e checklist de documentos        |
| `/matriculas/<id>/ficha/`    | Ficha de matrícula para imprimir                  |
| `/matriculas/<id>/contrato/` | Contrato para imprimir                            |
| `/financeiro/`               | Cobranças: filtros por mês, situação e tipo       |
| `/financeiro/gerar/<mat>/`   | Gera as mensalidades do ano de uma matrícula      |
| `/financeiro/<id>/receber/`  | Registra pagamento (forma, desconto, multa, juros)|
| `/financeiro/<id>/recibo/`   | Recibo para imprimir                              |
| `/financeiro/relatorio/`     | Relatório mensal de receitas e inadimplência      |
| `/documentos/`               | Livro de registro dos documentos emitidos         |
| `/documentos/emitir/`        | Escolher o aluno e emitir um documento            |
| `/documentos/ficha/<aluno>/` | Ficha individual do aluno (dados atuais)          |
| `/documentos/registros/<mat>/` | Registro escolar: frequência, resultado, parecer |
| `/ajuda/`                    | Tutorial passo a passo (qualquer pessoa logada)    |
| `/frequencia/`               | Frequência diária: escolher dia e turma (equipe)  |
| `/frequencia/chamada/<turma>/<AAAA-MM-DD>/` | Chamada do dia (presente, falta, justificada)  |
| `/frequencia/aluno/`         | Frequência por aluno e período                    |
| `/frequencia/relatorio/`     | Relatório mensal e consolidado por turma (+ CSV)  |
| `/calendario/`               | Calendário do mês (público); também `/calendario/ano/2026/` e `/calendario/agenda/` |
| `/calendario/calendario.ics` | Assinatura no Google Agenda / iPhone / Outlook    |
| `/calendario/eventos/`       | Gerenciar eventos (equipe)                        |
| `/calendario/feriados/`      | Gerar feriados do ano (equipe)                    |
| `/calendario/dias-letivos/`  | Conferência de 200 dias / 800 horas (equipe)      |
| `/pre-matricula/<código>/`   | Formulário público da família (link individual)   |
| `/pre-matriculas/`           | Solicitações recebidas (equipe)                   |
| `/pre-matriculas/novo-link/` | Gerar link para uma família (equipe)              |
| `/pre-matriculas/links/`     | Links gerados: copiar de novo e desativar (equipe)|
| `/financeiro/`               | Painel financeiro (gráficos de receitas e despesas)|
| `/financeiro/cobrancas/`     | Lista de cobranças                                |
| `/financeiro/despesas/`      | Despesas: lista, lançamento, detalhe e CSV        |
| `/documentos/folha-de-ponto/`| Folha de ponto dos professores                    |
| `/alunos/buscar/?q=`         | Sugestões de alunos enquanto se digita (JSON)     |
| `/`                          | Página inicial: anúncios, avisos, eventos, fotos  |
| `/galeria/`, `/avisos/`      | Álbuns de fotos e avisos (públicos)               |
| `/divulgacao/`               | Anúncios e álbuns (equipe)                        |
| `/administracao/`            | Anos, turmas, categorias, usuários, dados da escola|

## Financeiro

1. Na matrícula, informe mensalidade, vencimento e (se houver) a **bolsa/desconto em %**.
2. Em **Matrículas → (aluno) → Gerar mensalidades**, crie o carnê do ano. Meses já gerados não são duplicados.
3. Em **Financeiro**, use **Receber** para registrar o pagamento (Pix, dinheiro, cartão ou transferência) e imprima o **recibo**.

- **Situações**: pendente (a vencer), vencida, paga e cancelada. "Vencida" é calculada pela data, não precisa marcar.
- **Multa e juros**: padrão de 2% de multa e 1% ao mês (proporcional aos dias de atraso). Mude com as variáveis
  `FIN_MULTA_PERCENTUAL` e `FIN_JUROS_MENSAL_PERCENTUAL` (use `0` para desligar). Mantenha iguais ao contrato,
  que passa a citar esses percentuais. Na hora de receber, os valores podem ser ajustados ou zerados.
- **Descontos**: a bolsa da matrícula vale para as mensalidades geradas depois dela; abatimentos avulsos
  entram na cobrança ou no momento do recebimento.
- **Erros de lançamento**: cobranças em aberto podem ser editadas ou canceladas; pagamentos podem ser estornados.

## Documentos escolares

Documentos: declaração de matrícula, declaração de frequência, histórico (ou ficha de registros
escolares, na educação infantil), documento de transferência e ficha individual do aluno.

1. **Dados oficiais da escola**: preencha em **Administração → Dados da escola** (CNPJ, INEP, mantenedora, endereço,
   ato de credenciamento, direção e secretaria, com os atos de designação). Se faltar algo, a tela
   avisa antes de imprimir.
2. **Etapa de cada turma**: em **Administração → Turmas**, confira o campo **Etapa de ensino** (creche, pré-escola ou
   fundamental – anos iniciais). Ele define o modelo do documento. As turmas antigas vieram como "pré-escola".
3. **Registro escolar** (Matrículas → aluno → *Registro escolar*): dias letivos, faltas, resultado e parecer do ano.
   No fundamental, também os componentes curriculares e o resultado de cada um. É a base do histórico.
4. **Emitir**: Documentos → *Emitir documento*, ou o painel "Documentos escolares" na ficha do aluno.
   Cada documento recebe número (ano/0001) e fica guardado como foi emitido: a segunda via sai igual,
   mesmo que o cadastro mude depois. Um documento errado é **anulado** (continua no registro, marcado).
5. **PDF**: *Imprimir / salvar em PDF* funciona em qualquer navegador. Para o botão *Baixar PDF*, instale
   `pip install -r requirements-pdf.txt`.

Regras aplicadas (confirme com o conselho de educação do sistema de ensino da escola, que pode exigir elementos
adicionais): na educação infantil não há aprovação nem retenção (LDB, art. 31, I) e a frequência mínima de 60% vale
para a pré-escola (art. 31, IV); no fundamental, 75% (LDB, art. 24, VI); documentos escolares não podem ser
retidos por inadimplência (Lei 9.870/1999, art. 6º), então o sistema nunca bloqueia a emissão por pendência financeira.

## Frequência diária

App `frequencia`, feito para uso no celular (botões grandes, uma coluna, barra de salvar fixa). Só a equipe (`is_staff`) acessa.

- **Chamada:** em `/frequencia/`, escolha o dia e a turma. Lista os alunos com matrícula ativa na data. Cada aluno vem como *Presente*; toque em *Falta* ou *Justificada* para quem faltou. A justificativa é obrigatória para falta justificada. Dá para refazer a chamada de dias passados (não de dias futuros) e excluir uma chamada se não houve aula.
- **Dia letivo:** cada chamada registrada conta como um dia de aula da turma. O sistema avisa quando o dia não é letivo pelo calendário (feriado, recesso, fim de semana), mas deixa salvar (reposição, sábado letivo).
- **Falta justificada conta como falta** no cálculo do percentual; a justificativa fica só como registro da escola. Percentual = presenças ÷ dias com chamada.
- **Consulta por aluno:** presenças, faltas, justificativas e percentual em qualquer período, com alerta quando fica abaixo do mínimo da etapa (60% na pré-escola, 75% no fundamental, conforme `documentos/regras.py`). O alerta é informativo.
- **Relatório da turma:** mensal ou consolidado (ano letivo, bimestres ou datas livres), com grade dia a dia, impressão/PDF pelo navegador e planilha CSV. Aponta dias letivos sem chamada.
- **Documentos:** na consulta do aluno, "Gerar declaração de frequência com estes dados" preenche período, dias letivos e faltas. No registro escolar anual, "Preencher … pela frequência diária" preenche os campos (nada é gravado até você salvar).

Ao atualizar um projeto existente: `python manage.py migrate` (cria as tabelas `Chamada` e `Presenca`).

## Tutorial de uso (Ajuda)

Pensado para quem tem pouca familiaridade com tecnologia: letra grande, um assunto por vez, sem termos técnicos.

- **Primeiro acesso:** quando alguém entra pela primeira vez, o login leva direto ao tutorial de boas-vindas (`/ajuda/?primeira=1`). Quem entra por um link específico (`?next=`) vai ao destino pedido. Se a pessoa sair sem concluir, o tutorial aparece de novo no próximo login.
- **Sempre disponível:** botão **Ajuda** no menu e faixa "Primeira vez por aqui?" no painel.
- **Só ensina:** o tutorial não lê o que já foi cadastrado e não mostra pendências da escola. Ele é igual com o sistema vazio ou cheio.
- **Onde fica e o que fazer antes:** cada passo mostra o caminho no menu e um botão para abrir a tela. Para secretaria e administração há o passo **Onde fica cada coisa** (mapa com link para todos os módulos) e **A ordem certa das coisas** (a sequência de preparação, com o que cada etapa precisa antes: matrícula precisa de ano letivo, turma e aluno). Os passos de matrícula, pré-matrícula, frequência, financeiro e documentos trazem "Antes de começar, você precisa de:". As mensalidades **não** nascem sozinhas: são geradas na matrícula. A ordem e as dependências ficam em `REQUISITOS`, em `core/tutorial.py`.
- **Avisos nas próprias telas:** *Nova matrícula* e *Frequência* avisam, na hora, quando falta ano letivo, turma ou aluno, com botão para resolver.
- **Faixa no painel:** a faixa "Primeira vez por aqui?" aparece do 1º ao 5º login de cada pessoa e some a partir do 6º (a contagem é por usuário, em `TutorialVisto.logins`). O botão **Ajuda** do menu fica sempre disponível.
- **Conteúdo por perfil:** Família ou professor (painel, calendário, avisos e fotos), Secretaria (+ alunos, matrículas, pré-matrículas, frequência, financeiro, documentos, divulgação) e Administrador (+ administração). O texto fica em `core/tutorial.py`; o que estiver entre `[colchetes]` aparece desenhado como botão.
- **Acessibilidade:** botões **A−/A+** para o tamanho da letra (lembrado no aparelho), navegação por setas do teclado, funciona sem JavaScript (mostra todos os passos em sequência) e dá para imprimir.
- A tabela `TutorialVisto` guarda, por usuário, o número de logins e quando concluiu ou pulou o tutorial. Rode `python manage.py migrate` ao atualizar.

## Calendário escolar

1. **Região**: o padrão é **Tibau do Sul/RN** (a Praia da Pipa é distrito de Tibau do Sul), configurável em
   *Administração → Dados da escola*. Em *Calendário → Gerenciar → Gerar feriados*, escolha o ano: saem os feriados
   nacionais (Sexta-feira Santa calculada pela Páscoa), os pontos facultativos (Carnaval, Quarta de Cinzas, Corpus Christi),
   o estadual do RN (3 de outubro) e, opcionalmente, datas comemorativas (inclui o Dia do Professor, feriado escolar).
   **Os feriados municipais de Tibau do Sul não vêm prontos** (não há fonte oficial confirmada no sistema): cadastre-os
   como evento (categoria *Feriado municipal*, marcando *Repete todo ano*) conforme o calendário da prefeitura, e eles
   são copiados para os próximos anos. Natal/RN tem os municipais pré-cadastrados (6 de janeiro e 21 de novembro).
2. **Confira todo ano**: estaduais e municipais mudam por lei/decreto. Ao sair o decreto do ano, compare com a lista gerada.
   Pontos facultativos vêm como "sem aula"; edite o evento se a escola funcionar.
3. **Eventos**: reuniões, avaliações, conselho de classe, entrega de boletins, matrículas, recesso, sábado letivo etc.,
   com horário, local, turmas e visibilidade (pública ou só da equipe). Eventos marcados "não há aula" saem da conta dos dias letivos.
4. **Dias letivos**: em *Configurar o ano*, informe início e fim das aulas e as horas por dia. A tela *Dias letivos* confere o
   mínimo legal (800 horas de 60 min em, no mínimo, 200 dias) e mostra o total por mês e por bimestre.
5. **Famílias**: o calendário é público (só eventos marcados como públicos); aniversários de alunos aparecem apenas para a equipe.
   Há assinatura por link (.ics) e versão para imprimir ou baixar em PDF (PDF direto exige `requirements-pdf.txt`).

## Pré-matrícula online

1. A equipe gera um link individual em *Pré-matrículas → Gerar link* (escolhe o ano letivo; dá para enviar direto pelo
   WhatsApp). Vale por **14 dias** e só pode ser usado **uma vez** (um link por criança; irmãos precisam de links separados).
2. A família abre o link, sem login, e preenche os dados da criança, do responsável e de um **contato de emergência**.
3. A solicitação aparece em *Pré-matrículas* (e no painel, com a contagem das pendentes). A secretaria pode marcar
   *em análise*, **rejeitar** ou **aprovar**, escolhendo turma, mensalidade, taxa e vencimento. A turma precisa ter vaga.
4. Ao aprovar, numa única operação, são criados: aluno, responsável, contato de emergência, matrícula (com a lista de
   documentos) e, se a taxa for maior que zero, a cobrança da taxa em aberto. O sistema abre a matrícula para você
   **gerar as mensalidades**.
5. Se já existir um aluno com o mesmo nome e data de nascimento, o sistema avisa e só segue se você marcar
   *Usar o cadastro existente* (cria apenas a matrícula) — evita cadastro duplicado.
6. Link enviado por engano? Em *Links gerados* dá para desativá-lo.

Cuidados: o formulário coleta dados de crianças. Não divulgue os links publicamente, restrinja o acesso da equipe e
defina quanto tempo as solicitações rejeitadas ficam guardadas (LGPD). O pagamento da taxa é registrado no Financeiro;
cobrança automática por Pix exigiria integração com um provedor de pagamento e não está incluída.

## Página inicial, anúncios e fotos (Divulgação)

A página inicial (`/`) mostra, na ordem: **anúncios em destaque** (carrossel com a arte da escola, como o banner de
matrículas), a apresentação da escola, **avisos e novidades**, **próximos eventos** do calendário, **fotos das atividades**
e o contato (endereço com "Como chegar", telefone e WhatsApp). Quem é da equipe vê uma barra com atalhos para editar.

- **Anúncios** (menu *Divulgação*): título, categoria (rematrícula, evento, aviso…), imagem/banner, texto curto, botão com link,
  e **quando aparece**: data de início e de fim, então o anúncio entra e sai do ar sozinho. Dá para agendar, desativar
  ou deixar só como novidade (fora do carrossel). Para carregar a arte "Matrículas abertas 2027" já pronta:
  `python manage.py carregar_banner_inicial` (ou envie a imagem pelo formulário).
- **Álbuns de fotos**: crie o álbum, envie várias fotos de uma vez, escreva legendas e escolha a capa. As fotos são reduzidas
  e a **localização (GPS) é removida** automaticamente. O visitante abre a foto ampliada e navega com setas ou deslizando.
- **Quem vê cada álbum**: *rascunho* (só a equipe), *só com login* (famílias e equipe) ou *qualquer pessoa*. Para publicar é
  preciso confirmar a **autorização de uso de imagem** dos responsáveis. Evite nomes completos de crianças nas legendas.
- As fotos dos álbuns ficam na pasta `midia_privada/` (fora de `media/`) e só saem pelo sistema, respeitando a visibilidade:
  **inclua essa pasta no backup e não a exponha no servidor web**. Os banners dos anúncios ficam em `media/anuncios/`.
- Telefone, endereço, frase de destaque, texto de apresentação e Instagram vêm de *Administração → Dados da escola*.

## Busca de aluno por digitação

Ao escolher um aluno (por exemplo em *Nova matrícula*), digite o nome: a lista de sugestões aparece e vai diminuindo
a cada letra, sem diferenciar maiúsculas nem acentos ("jose" acha "José"). Cada sugestão traz nascimento, responsável e
turma, para separar alunos com o mesmo nome. Use ↑ ↓ e Enter, ou clique.

## Administração

Em **Administração** (menu): anos letivos (com cópia das **turmas do ano anterior** ao virar o ano), turmas, categorias
de despesa, feriados do ano e, para administradores, **usuários** (perfil, desativar, redefinir senha) e **dados da escola**.
O painel técnico do Django (`/admin/`) continua existindo só como recurso de manutenção e não é mais necessário no dia a dia.

## Despesas e painel financeiro

**Financeiro** abre o *Painel*: receitas recebidas, despesas, resultado e inadimplência, com gráfico mensal de
receitas × despesas, pizza por categoria e os maiores gastos. Filtre por ano e mês.
- **Lançar despesa**: descrição, data, categoria, valor, fornecedor, forma de pagamento, nº da nota e comprovante
  (PDF ou foto, até 5 MB). *Salvar e lançar outra* agiliza várias compras seguidas.
- **Despesas**: lista com busca e filtros, detalhe de cada gasto, edição, exclusão e **exportação para CSV** (abre no Excel).
- As categorias (material, aluguel, salários…) são editáveis em *Administração → Categorias de despesa*.
- O *Relatório mensal* também mostra as despesas e o resultado do mês.
- Comprovantes ficam em `media/`; em produção sirva essa pasta por um caminho protegido.

## Folha de ponto de professores

*Documentos → Folha de ponto (professores)*: informe o nome (ou vários, um por linha), o mês e o ano. Sai uma página A4 por
professor, com os dias do mês, fins de semana e **feriados/recessos do calendário** já marcados, colunas de entrada, saída,
intervalo, total, assinatura e observações. Imprima ou salve em PDF.

## Dados da escola nas impressões

CNPJ, endereço, cidade (foro), telefone, atos oficiais, direção e os percentuais de multa e juros ficam em
**Administração → Dados da escola** (só administradores). O que ficar em branco usa o valor padrão de `ESCOLA`,
`FINANCEIRO` e `CALENDARIO` em `config/settings.py` (que também podem vir de variáveis de ambiente, como `ESCOLA_CNPJ`).
O texto do contrato é um **modelo**: peça a revisão de um advogado antes de usar.

## Produção (PostgreSQL)

O projeto lê tudo de **variáveis de ambiente**. O modelo completo está em [.env.example](.env.example).
Com `DJANGO_DEBUG=0`, o sistema **não sobe** sem `DJANGO_SECRET_KEY` e `DATABASE_URL`, liga HTTPS (cookies seguros, HSTS,
redirecionamento) e serve os arquivos estáticos pelo WhiteNoise.

| Variável | Exemplo |
| --- | --- |
| `DJANGO_DEBUG` | `0` |
| `DJANGO_SECRET_KEY` | gere com `python -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `DJANGO_ALLOWED_HOSTS` | `margaretschool.com.br,www.margaretschool.com.br` |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://margaretschool.com.br,https://www.margaretschool.com.br` |
| `DATABASE_URL` | `postgres://margaret:SENHA@localhost:5432/margaret_school` |
| `DB_SSL_REQUIRE` | `1` em bancos gerenciados que exigem SSL |

### 1. Criar o banco

```sql
CREATE USER margaret WITH PASSWORD 'troque-esta-senha';
CREATE DATABASE margaret_school OWNER margaret ENCODING 'UTF8';
```

### 2. Instalar e publicar (a cada deploy)

```bash
pip install -r requirements.txt            # inclua requirements-pdf.txt para o botão "Baixar PDF"
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py check --deploy
gunicorn config.wsgi --bind 0.0.0.0:8000 --workers 3 --timeout 120
```

Na primeira vez, crie o administrador com `python manage.py createsuperuser` (ou traga os dados do SQLite, abaixo).

O `check --deploy` avisa sobre `SECURE_HSTS_INCLUDE_SUBDOMAINS` e `SECURE_HSTS_PRELOAD`. Os dois ficam desligados
de propósito: ligue `DJANGO_HSTS_SUBDOMAINS=1` só se **todos** os subdomínios tiverem HTTPS.

### 3. Proxy (Nginx ou a hospedagem)

- Termine o HTTPS no proxy e repasse `X-Forwarded-Proto` e `Host` para o Gunicorn.
- Aumente o limite de envio para os álbuns de fotos (até 30 fotos de 12 MB por vez), por exemplo `client_max_body_size 400M;`.
- **Não** sirva `media/` nem `midia_privada/` direto pelo proxy: o sistema entrega esses arquivos conferindo quem pode
  ver (banners são públicos; fotos de alunos e comprovantes, só para a equipe; fotos de álbuns, conforme a visibilidade).

### Levar os dados do SQLite para o PostgreSQL

```bash
# 1) Com o SQLite (sem DATABASE_URL), exporte:
python -X utf8 manage.py dumpdata --natural-foreign --natural-primary   -e contenttypes -e auth.permission -e admin.logentry -e sessions --indent 2 -o dados.json
# 2) Com DATABASE_URL apontando para o PostgreSQL vazio:
python manage.py migrate
python -X utf8 manage.py loaddata dados.json
```

Copie também as pastas `media/` e `midia_privada/` para o servidor. O `dados.json` tem dados pessoais:
apague-o depois da importação.

### Backup

Faça cópia diária do banco **e** das duas pastas de arquivos:

```bash
pg_dump --format=custom --file=margaret-$(date +%F).dump "$DATABASE_URL"
tar czf arquivos-$(date +%F).tar.gz media midia_privada
```

Para restaurar: `pg_restore --clean --no-owner --dbname "$DATABASE_URL" margaret-AAAA-MM-DD.dump`.

# margaretschool

## Recuperação de senha e e-mails

- **Esqueci minha senha** (tela de entrada): a pessoa informa o e-mail e recebe um link válido por 24 h, de uso único. A resposta na tela é sempre a mesma (não revela se o e-mail existe) e há limite de 1 pedido por minuto por e-mail.
- **Convite por e-mail**: em Administração → Usuários → Novo usuário, marque “Enviar convite por e-mail”; a pessoa cria a própria senha. Na lista, “Enviar link de senha” reenvia o link.
- **Administração → E-mail** mostra se o envio está configurado e manda um e-mail de teste (também: `python manage.py enviar_email_teste destino@exemplo.com`).
- Configuração (variáveis de ambiente): `RESEND_API_KEY` + `DEFAULT_FROM_EMAIL` (recomendado na Railway, pois a Railway bloqueia SMTP fora do plano Pro), ou `EMAIL_HOST`/`EMAIL_PORT`/`EMAIL_HOST_USER`/`EMAIL_HOST_PASSWORD`. Sem nada configurado, os e-mails só aparecem no log. O domínio do remetente precisa estar verificado no provedor (Resend).

## Rematrícula por link e avisos à equipe

- **Rematrícula por link:** em Matrículas → Rematrículas, marque os alunos e clique em “Gerar link de rematrícula”. Cada família recebe um link próprio (WhatsApp ou copiar), válido por 14 dias e de uso único. O formulário já vem com os dados atuais (o nome e o nascimento da criança não mudam); a família confere, atualiza e envia.
- **Aprovação:** a secretaria abre a solicitação (aviso “Rematrícula”), define turma e valores e aprova. O sistema cria a matrícula do tipo rematrícula e atualiza o cadastro do aluno e do responsável com o que a família enviou.
- **Avisos:** toda solicitação (matrícula nova ou rematrícula) gera (1) selo vermelho no menu “Pré-matrículas” e um aviso na tela da equipe logada, atualizado a cada minuto sem recarregar, e (2) e-mail para todos os administradores ativos que tenham e-mail cadastrado (precisa do e-mail configurado — veja a seção anterior).
- **Portal da família desligado:** a home e o menu não mostram mais “Portal da família”/“Entrar” (há só “Acesso da equipe” no rodapé) e contas sem acesso de equipe não conseguem entrar. Para religar: variável `DJANGO_PORTAL_FAMILIA=1`.

## Matrícula online em etapas

O link de matrícula/rematrícula abre um passo a passo (5 etapas, pensado para celular): criança → responsável → endereço e saúde → contato de emergência → revisão. Cada etapa só avança com os dados essenciais corretos (CPF com dígitos verificadores, telefone com DDD, e-mail, endereço, contato de emergência, pergunta de saúde). O CEP preenche o endereço (ViaCEP). O que a família digita fica guardado só na aba do navegador até enviar. Ao final a família recebe um número de pedido (ex.: `MS2027-00012`) e, se informou e-mail, uma confirmação. Sem JavaScript o formulário continua funcionando em uma página só.

## Domínio próprio (margaretschool.com.br)

1. Railway → Settings → Networking → *Custom Domain*: adicione `margaretschool.com.br` e `www.margaretschool.com.br` e crie no provedor do domínio os registros DNS que a Railway mostrar (CNAME/ALIAS).
2. Variáveis: `DJANGO_ALLOWED_HOSTS=margaretschool.com.br,www.margaretschool.com.br`, `DJANGO_CSRF_TRUSTED_ORIGINS=https://margaretschool.com.br,https://www.margaretschool.com.br` e `DJANGO_CANONICAL_HOST=margaretschool.com.br` (quem entra por www é redirecionado ao endereço sem www).
3. E-mail pelo domínio: no Resend, verifique `margaretschool.com.br` (registros SPF/DKIM no DNS) e use `DEFAULT_FROM_EMAIL=Margaret School <margaret@margaretschool.com.br>`.
4. Google: cadastre o site no Search Console e envie `https://margaretschool.com.br/sitemap.xml`. Só a página inicial, avisos, galeria e calendário públicos são indexáveis; o resto recebe `noindex`.


## Matrícula pelo site: taxa, vagas limitadas e vaga extra

- **Configuração** (Administração → Dados da escola → *Matrícula pelo site*): abrir/fechar a matrícula online, ano letivo, **taxa de matrícula (R$)**, horas de reserva da vaga, aviso de "sem vagas" e a **chave PIX** da escola (gera QR Code e PIX copia e cola).
- **Vagas**: o limite é o campo *Vagas* da turma (em branco = sem limite). Contam matrículas ativas + pedidos online **aceitos** que seguram vaga (pago, sem cobrança, ou com a reserva ainda valendo). Pedido ainda não aceito não segura vaga. Reserva vencida sem pagamento devolve a vaga. O envio é conferido com a turma travada no banco, então duas famílias não levam a mesma última vaga.
- **Página pública `/matricula/`**: lista as turmas com "N vagas"; as lotadas aparecem como *Indisponível* com o aviso para consultar a escola. Quando todas esgotam, mostra o telefone da escola.
- **Vaga extra**: em *Pré-matrículas → Novo link*, marque "Vaga extra" para gerar um link que ignora o limite; a família preenche e paga normalmente. Dá para definir uma taxa só para aquele link (0 = isenta). Rematrícula por link não cobra taxa, salvo se o link tiver valor.
- **Fluxo (aceite antes do pagamento)**: a família envia a pré-matrícula **sem pagar**; o pedido fica *em análise* (a família recebe e-mail de recebimento dizendo que a taxa só será cobrada se o pedido for aceito). Na análise, a secretaria clica em **Aceitar e enviar link de pagamento**: o sistema reserva a vaga (só se a turma tiver vaga, salvo link de vaga extra), cria a cobrança e envia o e-mail de aceite com o link de pagamento e a lista dos documentos que faltam. Há também **Reenviar e-mail de aceite** e **Cobrar documentos por e-mail**. Pedidos antigos que já tinham cobrança foram marcados como aceitos pela migração.
- **Pagamento**: depois do aceite, a família vê valor, prazo e PIX na página `/pre-matricula/<token>/pedido/` (também enviada por e-mail). Por enquanto a confirmação é manual: a secretaria confere o PIX (identificador = protocolo) e clica em **Confirmar pagamento recebido** na análise do pedido; também pode **dispensar a taxa**. Aprovar sem taxa paga exige marcar a confirmação.
- A integração automática (Mercado Pago, com baixa por webhook) está descrita na seção "Cobrança automática pelo Mercado Pago".


## E-mails da escola e login

- **Remetente** (`DEFAULT_FROM_EMAIL`): `margaret@margaretschool.com.br`. **Caixa da direção** (`EMAIL_DIRECAO`): `direcao@margaretschool.com.br` — recebe os avisos de pré-matrícula/rematrícula, taxa de matrícula e demais avisos da escola.
- No Resend, o domínio `margaretschool.com.br` precisa estar verificado para o envio funcionar.
- O nome de usuário no login **não diferencia maiúsculas de minúsculas** (`Makarios` = `makarios`); a senha continua diferenciando. Não é possível cadastrar dois usuários que só diferem na caixa.

## Cobrança automática pelo Mercado Pago (PIX)

Usa a **API de Orders** do Mercado Pago (a de Payments, `/v1/payments`, está sendo descontinuada). Com `MERCADOPAGO_ACCESS_TOKEN` definido, cada pedido **aceito** com taxa gera uma order com pagamento PIX (`POST /v1/orders`, que vence junto com a reserva da vaga). A família vê o QR Code e o copia e cola, e o pagamento é **baixado sozinho** pelo webhook (direção e família recebem e-mail). Sem o token, vale o PIX estático da escola com confirmação manual. Se o Mercado Pago falhar na hora do aceite, o sistema cai no PIX estático e o pedido não se perde; ao **reenviar o e-mail de aceite**, o sistema tenta criar a cobrança de novo (e cria outra se a anterior venceu).

Variáveis (Railway): `MERCADOPAGO_ACCESS_TOKEN` (Access Token de produção da aplicação; para testar, use o de teste) e `MERCADOPAGO_WEBHOOK_SECRET` (assinatura secreta do webhook).

No painel do Mercado Pago (mercadopago.com.br/developers → Suas integrações → sua aplicação → Webhooks): URL de produção `https://margaretschool.com.br/webhooks/mercadopago/`, evento **Order (Mercado Pago)** (tópico `order`), e copie a **assinatura secreta** para `MERCADOPAGO_WEBHOOK_SECRET`. O webhook só dá a baixa depois de consultar a order na API (`GET /v1/orders/{id}`, status `processed`, mesma referência do pedido e valor igual ou maior que a taxa), então notificações falsas não marcam nada como pago.

## E-mail de matrícula confirmada (envio manual)

Na página de qualquer matrícula (nova ou de aluno já cadastrado) há o painel **E-mail de matrícula confirmada**: escolha o responsável (só aparecem os que têm e-mail) ou digite outro endereço, acrescente um recado opcional e envie. O e-mail sai de `margaret@…` com resposta para a direção, e a página mostra quando e para quem foi o último envio. Ao aprovar uma pré-matrícula, o sistema não envia nada sozinho; a secretaria decide quando clicar.

## Tabela de mensalidades

Em *Administração → Dados da escola → Tabela de mensalidades* ficam os 4 valores (sem refeições): Educação Infantil e Ensino Fundamental, cada um em tempo integral (turma de turno *Integral*) e em meio período (turno *Manhã* ou *Tarde*). Valores atuais: Infantil integral R$ 898,00 · Fundamental integral R$ 995,00 · Infantil meio período R$ 459,00 · Fundamental meio período R$ 469,00. Ao escolher a turma numa nova matrícula, ou ao aprovar uma pré-matrícula, a mensalidade vem preenchida com o valor da tabela e continua editável (bolsas, acordos). Matrículas já feitas não mudam.

**Mensalidade por turma:** cada turma tem o campo *Mensalidade da turma (R$)* (em *Administração → Turmas*). Ele tem prioridade sobre a tabela de valores; em branco, vale a tabela (etapa + turno). Ao atualizar o sistema, turmas sem valor que tenham o preço escrito ao lado do nome (ex.: "… (sem refeições) 995") recebem esse valor automaticamente; as demais ficam em branco.

## Documentos da matrícula (enviados pelo link)

Na matrícula nova a família anexa, na etapa **Documentos**, fotos ou PDF de: certidão de nascimento da criança, cartão de vacina, RG e CPF do responsável e comprovante de residência (até 3 arquivos de 8 MB por documento). **Não bloqueia o envio**: sem algum documento o pedido entra como *documentos pendentes* e a família completa depois pelo mesmo link (a página do pedido, também enviada por e-mail). Rematrícula não pede documentos.

- A secretaria vê os arquivos na análise do pedido (e na lista aparece "Docs pendentes"); no painel há o link para mandar à família por WhatsApp. Os arquivos só abrem para a equipe logada.
- Segurança: o tipo é conferido pelo **conteúdo** (PDF, JPG, PNG, WEBP ou HEIC; qualquer outra coisa é recusada), o nome no disco é aleatório, a pasta fica fora de `media/` e a resposta sai com `no-store` e `nosniff`.
- **Importante na Railway:** os arquivos ficam em `DJANGO_MIDIA_PRIVADA` (padrão `midia_privada/`). O disco da Railway é apagado a cada deploy, então crie um **Volume** (ex.: montado em `/data`) e defina `DJANGO_MIDIA_PRIVADA=/data/midia_privada` e `DJANGO_MEDIA_ROOT=/data/media` (esta última guarda as fotos dos alunos e os comprovantes de despesa). Sem o Volume, os documentos somem no próximo deploy.
- Dados pessoais de crianças: faça cópia periódica do volume e apague os documentos de pedidos rejeitados quando não forem mais necessários.

## Links de pagamento avulso (PIX e cartão)

Em **Financeiro → Links de pagamento** a secretaria cria uma cobrança avulsa e envia o link (`/pagar/<código>/`). A página mostra o PIX (QR e copia e cola) e, se o cartão estiver ligado, um botão que leva ao Checkout Pro do Mercado Pago (o cartão é digitado na página do Mercado Pago, nunca no site).

- **Parcelamento:** até quantas parcelas; e quem paga o custo: a família (o Mercado Pago soma o acréscimo do parcelamento na tela de pagamento, sem a escola informar percentual) ou a escola, sem acréscimo até N parcelas (`installments.interest_free`). A taxa do cartão à vista é descontada pelo Mercado Pago da escola.
- O webhook "Order (Mercado Pago)" dá a baixa dos dois meios. Se alguém pagar por PIX e por cartão, a direção recebe um aviso de pagamento em duplicidade.

## Link de pagamento das mensalidades

Na tela de uma cobrança em aberto, **Gerar link** cria o link (PIX, cartão de crédito e débito) com o valor de hoje (multa e juros incluídos se estiver vencida) e **Enviar por e-mail ao responsável** manda o link ao contratante (ou a outro responsável com e-mail). Quando a família paga, o webhook registra o pagamento no Financeiro (forma Pix ou Cartão) e o recibo fica disponível.
Em **Financeiro → Cobranças**, **Enviar links do mês** faz isso para todas as mensalidades em aberto do mês filtrado (quem já recebeu não recebe de novo). Para enviar sozinho, agende `python manage.py enviar_links_mensalidades --dias 5` (variável `SITE_URL` define o endereço usado nos e-mails).

## Carnê de boletos (Asaas)

O Asaas é usado só para o carnê; PIX, cartão e débito continuam no Mercado Pago. Na matrícula, **Gerar carnê (boletos)** cria no Asaas um parcelamento com as mensalidades em aberto que ainda vão vencer (parcelas iguais, meses seguidos, mesmo dia; exige o CPF do responsável financeiro) e liga cada boleto à sua mensalidade. **Baixar carnê** traz o PDF pronto para imprimir. O boleto cobra depois do vencimento a mesma multa e os mesmos juros do Financeiro.
Quando um boleto é pago, o webhook `https://margaretschool.com.br/webhooks/asaas/` (eventos de cobrança recebida/confirmada, com o token em `ASAAS_WEBHOOK_TOKEN`) dá a baixa na mensalidade com a forma Boleto. Se a mensalidade for paga por outro meio ou cancelada, o boleto é apagado no Asaas.
O dinheiro do boleto fica no saldo do Asaas e precisa ser transferido por Pix ou TED para a conta da escola.
