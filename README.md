# Painel de Demandas Judiciais – SESAP/RN

Dashboard local para a aba **Geral** da *SESAP – Planilha Principal*.
Um servidor Python lê a planilha **privada** com a **sua conta Google** (permissão só de leitura) e mostra o painel em http://127.0.0.1:8765. O botão **⟳ Atualizar dados** lê a planilha de novo na hora.

```
dashboard_plan_sesap/
├── iniciar.bat          ← clique duas vezes para abrir o painel
├── server.py            ← servidor local (Google Sheets API + páginas)
├── config.json          ← ID da planilha, aba, porta
├── requirements.txt
├── web/index.html       ← dashboard (gráficos, filtros, mapa, tabela)
└── credenciais/         ← client_secret.json e token.json (NÃO compartilhar)
```

## 1. Configuração (uma única vez, ~5 min)

A API do Google precisa de um "cliente OAuth" que identifique o aplicativo. Ele é gratuito e fica na sua conta:

1. Acesse https://console.cloud.google.com/ e crie um projeto (ex.: `painel-sesap`).
2. **APIs e serviços › Biblioteca** → procure **Google Sheets API** → **Ativar**.
3. **APIs e serviços › Tela de consentimento OAuth** (ou "Google Auth Platform"):
   - Tipo de usuário: **Interno**, se a conta for de uma organização (Workspace); senão, **Externo**.
   - Preencha o nome do app e o seu e-mail.
   - Se escolheu *Externo*: em **Público-alvo / Usuários de teste**, adicione o seu próprio e-mail.
4. **APIs e serviços › Credenciais › Criar credenciais › ID do cliente OAuth**
   - Tipo de aplicativo: **App para computador**.
   - Baixe o JSON e salve como `credenciais/client_secret.json`.

## 2. Uso

Clique duas vezes em **`iniciar.bat`** ou rode:

```powershell
python -m pip install -r requirements.txt
python server.py
```

- **Na primeira vez**, o navegador abre para você entrar com a conta Google que tem acesso à planilha. O acesso fica salvo em `credenciais/token.json` e não é pedido de novo.
- Depois disso, o painel abre sozinho. Para ver dados novos, basta clicar em **⟳ Atualizar dados**.
- O servidor só aceita conexões desta máquina (`127.0.0.1`).

Outras opções:

```powershell
python server.py --csv data/geral.csv   # modo offline, usando um CSV exportado
python server.py --porta 9000 --sem-navegador
```

> **Trocar de conta / aviso "token revogado":** apague `credenciais/token.json` e rode de novo.
> **Alternativa sem login interativo:** coloque a chave de uma *conta de serviço* em `credenciais/service_account.json` e compartilhe a planilha (somente leitura) com o e-mail dessa conta. O servidor dá prioridade a ela.

## 3. Mapa por município

Por enquanto é um esboço com **valores ilustrativos**. O mapa passa a usar dados reais sozinho quando encontrar uma destas fontes:

1. Uma coluna **`Município`** na aba Geral. O mapa conta processos por município e obedece aos filtros.
2. Uma aba **`Demandas_Municipios`** com as colunas `Município | Quantidade`. O nome da aba pode ser mudado em `config.json`.

Os nomes são comparados sem acento e sem diferença de maiúsculas, usando os nomes oficiais do IBGE. A malha municipal vem da API do IBGE, então o mapa precisa de internet.
