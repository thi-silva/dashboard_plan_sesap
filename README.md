# Painel de Demandas Judiciais – SESAP/RN

Dashboard para avaliação dos dados da aba **Geral** da *SESAP – Planilha Principal*.
Disponível em **Streamlit** (`app.py`, pronto para publicar online) e em servidor local (`server.py` + `web/index.html`).

## 1. Publicar online no Streamlit Community Cloud (atualização diária ao vivo)

1. Suba o repositório para o GitHub (este projeto já está em `https://github.com/thi-silva/dashboard_plan_sesap`).
2. Crie uma **Conta de Serviço** no [Google Cloud Console](https://console.cloud.google.com/):
   - Ative a **Google Sheets API**.
   - Em **IAM e administrador › Contas de serviço**, crie uma conta (ex.: `painel-sesap`) e gere uma chave **JSON**.
   - Compartilhe a planilha privada no Google Sheets (**Leitor**) com o e-mail dessa conta de serviço (`...@...iam.gserviceaccount.com`).
3. Acesse https://share.streamlit.io/, clique em **New app**, selecione o repositório `thi-silva/dashboard_plan_sesap`, branch `main` e arquivo principal **`app.py`**.
4. Em **Advanced settings › Secrets**, cole o conteúdo do JSON da conta de serviço no formato TOML (veja o modelo em `.streamlit/secrets.toml.example`).
5. Ao clicar em **Deploy**, o painel ficará online. O botão **⟳ Atualizar dados** limpa o cache e lê a planilha do Google na hora.

## 2. Rodar localmente (Streamlit)

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

- Se existir `credenciais/service_account.json` ou `credenciais/token.json`, lê a planilha ao vivo.
- Caso contrário, usa automaticamente `data/geral.csv` (se disponível).

## 3. Mapa por município

Gera informações a partir da base de dados com códigos do município contito da planilha, respeitando o padrão de estrutura dos números dos processos judciais:

1. Uma coluna **`Município`** na aba Geral (respeita os filtros).
2. Uma aba **`Demandas_Municipios`** com as colunas `Município | Quantidade`.
