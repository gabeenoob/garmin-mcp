# Garmin Connect MCP

Servidor MCP que consulta dados da Garmin Personal API e disponibiliza ferramentas
para clientes MCP compatíveis com Streamable HTTP.

## O que já está implementado

- `ping`: verifica a autenticação Garmin.
- `get_recent_activities`: lista atividades recentes.
- `search_activities`: pesquisa atividades por intervalo de datas.
- `get_activity_details`: detalhes completos da atividade.
- `get_activity_fit_data`: arquivo FIT decodificado, incluindo registros detalhados e paginação.
- `get_daily_health_history`: resumo diário, sono, Body Battery, estresse, passos, FC, HRV e SpO2.
- `get_vo2_max_history`: histórico oficial de VO2 máximo.
- `get_heart_rate_zones`: zonas configuradas no Garmin Connect.
- `get_activity_types`: tipos de atividade Garmin.

Os valores são consultados na Garmin. O servidor não calcula Training Readiness,
Training Status ou Training Load.

## Requisitos

Python 3.11 ou superior recomendado.

## Instalação no Windows (PowerShell)

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Abra `.env` e configure `GARMIN_PERSONAL_API_KEY` e `MCP_ACCESS_TOKEN`. Gere o token MCP com um comando como `python -c "import secrets; print(secrets.token_urlsafe(32))"` e cole o resultado em `MCP_ACCESS_TOKEN`. Guarde esse segredo: ele será usado pelo cliente remoto.

## Executar

```powershell
python server.py
```

O endpoint MCP local será:

`http://127.0.0.1:8000/mcp`

Todas as requisições precisam enviar `Authorization: Bearer <MCP_ACCESS_TOKEN>`. Sem o token correto, o servidor responde HTTP 401.

Mantenha o terminal aberto enquanto o cliente MCP estiver conectado.

## Segurança e hospedagem

- Nunca publique `.env`, tokens Garmin, arquivos FIT ou dados pessoais.
- A chave Garmin deve permanecer somente no ambiente do servidor.
- `MCP_HOST` e `PORT` permitem configurar o endereço e a porta para uma plataforma
  de hospedagem.
- O servidor já exige autenticação Bearer com `MCP_ACCESS_TOKEN`.
- Para uso remoto, publique atrás de HTTPS e cadastre `MCP_ACCESS_TOKEN` como
  variável secreta na hospedagem. Configure o mesmo token no cliente MCP.
- Nunca use a chave Garmin como token de acesso MCP.

## Teste local

Com o servidor rodando em um terminal, em outro terminal execute:

```powershell
.venv\Scripts\Activate.ps1
python tests\test_client.py
```

O teste consulta a Garmin e pode levar algum tempo dependendo da resposta da API.


## Deploy no Render

O arquivo `render.yaml` configura um Web Service Python no plano Free. O Render fornece HTTPS automaticamente.

1. Envie somente os arquivos do projeto ao GitHub. **Não envie `.env`, `.venv`, dados pessoais nem arquivos FIT.**
2. No Render, crie um Blueprint a partir do repositório GitHub e aplique a configuração `render.yaml`.
3. Na configuração do serviço, preencha `GARMIN_PERSONAL_API_KEY` e `MCP_ACCESS_TOKEN` como variáveis secretas. Não coloque esses valores no repositório.
4. O endereço MCP será `https://SEU-SERVICO.onrender.com/mcp`.

O plano Free do Render suspende serviços após 15 minutos sem atividade; a primeira chamada após suspensão pode demorar enquanto o serviço volta a iniciar.
