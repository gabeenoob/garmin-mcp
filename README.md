# Garmin Connect MCP

Servidor MCP remoto para consultar seus próprios dados do Garmin Connect em assistentes de IA compatíveis com o Model Context Protocol (MCP).

O projeto atua como uma ponte: sua chave pessoal Garmin fica no servidor; o assistente recebe apenas um token separado para acessar as ferramentas do MCP. O servidor atual oferece **somente leitura**.

> **Importante antes de publicar:** este repositório contém código e documentação, não as credenciais de ninguém. Cada pessoa deve criar sua própria chave Garmin, gerar seu próprio token MCP e hospedar sua própria instância. Nunca use o servidor público de outra pessoa para enviar seus dados de saúde.

## Conteúdo

- [O que faz](#o-que-faz)
- [Ferramentas disponíveis](#ferramentas-disponíveis)
- [Como funciona a segurança](#como-funciona-a-segurança)
- [O que você precisa](#o-que-você-precisa)
- [1. Obter sua chave Garmin](#1-obter-sua-chave-garmin)
- [2. Baixar e configurar o projeto](#2-baixar-e-configurar-o-projeto)
- [3. Gerar seu token MCP](#3-gerar-seu-token-mcp)
- [4. Hospedar gratuitamente no Render](#4-hospedar-gratuitamente-no-render)
- [5. Conectar a uma IA](#5-conectar-a-uma-ia)
- [Execução local](#execução-local)
- [Limitações conhecidas](#limitações-conhecidas)
- [Privacidade e segurança](#privacidade-e-segurança)
- [Contribuições](#contribuições)

## O que faz

O Garmin Connect MCP permite que um assistente de IA consulte informações que a Garmin disponibiliza pela Garmin Personal API, sem precisar exportar manualmente atividades ou arquivos FIT a cada conversa.

Exemplos de uso:
- Analisar suas corridas e treinos recentes.
- Consultar distância, duração, ritmo, frequência cardíaca e detalhes de atividades.
- Examinar splits e registros detalhados de arquivos FIT, quando disponíveis.
- Acompanhar sono, HRV, Body Battery, estresse, passos, frequência cardíaca diária e SpO2.
- Consultar histórico de VO2 máximo e suas zonas cardíacas.
- Comparar períodos e identificar tendências com base nos dados retornados pela Garmin.

A interpretação dos dados é feita pelo assistente de IA. O servidor consulta e entrega os dados; não é um serviço de diagnóstico médico nem substitui orientação profissional.

## Ferramentas disponíveis

| Ferramenta | O que retorna |
|---|---|
| `ping` | Verifica se o servidor está ativo e se a autenticação com a Garmin funciona. |
| `get_recent_activities` | Lista atividades recentes. |
| `search_activities` | Pesquisa atividades em um intervalo de datas. |
| `get_activity_details` | Detalhes completos de uma atividade, incluindo resumos e splits fornecidos pela Garmin. |
| `get_activity_fit_data` | Baixa e decodifica o FIT original, com paginação dos registros. |
| `get_daily_health_history` | Histórico diário: resumo, sono, Body Battery, estresse, passos, FC, HRV e SpO2. |
| `get_vo2_max_history` | Histórico oficial de VO2 máximo. |
| `get_heart_rate_zones` | Zonas cardíacas configuradas no Garmin Connect. |
| `get_activity_types` | Tipos de atividade reconhecidos pela Garmin. |

As ferramentas aceitam parâmetros como datas, quantidade de atividades e paginação, conforme o schema de cada ferramenta.

**Integridade dos dados:** os valores são retornados a partir das respostas da Garmin. O projeto não inventa métricas nem calcula Training Readiness, Training Status ou Training Load. Se a Garmin não fornecer um dado, ele deve ser tratado como indisponível — não como zero. A identificação de exercícios individuais em atividades de musculação pode não ser confiável nos dados de origem.

## Como funciona a segurança

Há duas credenciais diferentes e elas não devem ser confundidas:

1. **`GARMIN_PERSONAL_API_KEY`**: chave pessoal obtida na Garmin. Fica somente no ambiente privado do seu servidor e permite que ele acesse seus dados Garmin.
2. **`MCP_ACCESS_TOKEN`**: segredo criado por você. O assistente usa esse token no cabeçalho `Authorization: Bearer` para acessar sua instância MCP.

O assistente de IA **não precisa receber sua chave Garmin**. Ele recebe somente o token MCP. O servidor valida esse token antes de aceitar chamadas. Sem um token válido, responde `401 Unauthorized`.

O token MCP não precisa ser memorizável. Deve ser aleatório, exclusivo e difícil de adivinhar. Gere um token diferente para cada instalação. Não reutilize o token de demonstração ou de outra pessoa.

## O que você precisa

- Uma conta Garmin Connect com acesso à Garmin Personal API.
- Uma chave Garmin Personal API própria.
- Uma conta GitHub para baixar o código (ou o ZIP do repositório).
- Uma conta Render para a hospedagem gratuita descrita abaixo.
- Uma IA/cliente que aceite servidores MCP remotos por Streamable HTTP e autenticação Bearer.
- Para instalação local: Python 3.11 ou superior.

## 1. Obter sua chave Garmin

A chave usada por este projeto é a **Garmin Personal API key** — não é a senha da sua conta Garmin, nem um token de acesso MCP.

1. Entre no Garmin Connect pelo navegador.
2. Acesse a área oficial da Garmin para a Personal API: [Garmin Connect Developer Program](https://developer.garmin.com/gc-developer-program/).
3. Leia e siga o processo de acesso/solicitação da Garmin Personal API disponível para sua conta. A disponibilidade e os requisitos são definidos pela Garmin e podem mudar.
4. Copie sua chave pessoal quando ela for disponibilizada.

**Atenção:** nunca coloque sua senha Garmin neste projeto. Se a Garmin não disponibilizar uma Personal API key para sua conta, não tente substituí-la pela senha. Consulte a documentação e os termos oficiais da Garmin.

## 2. Baixar e configurar o projeto

1. Abra o repositório: [github.com/gabeenoob/garmin-mcp](https://github.com/gabeenoob/garmin-mcp).
2. Clique em **Code → Download ZIP**.
3. Extraia o ZIP em uma pasta no computador.
4. Dentro da pasta extraída, localize o arquivo `.env.example`.
5. Faça uma cópia dele e renomeie a cópia para **`.env`** (sem `.example`).
6. Abra o arquivo `.env` em um editor de texto e preencha as duas variáveis:

```dotenv
GARMIN_PERSONAL_API_KEY=COLE_SUA_CHAVE_GARMIN_AQUI
MCP_ACCESS_TOKEN=COLE_SEU_TOKEN_MCP_AQUI
MCP_HOST=0.0.0.0
MCP_PORT=8000
```

Não coloque aspas em volta dos valores, a menos que seu segredo realmente contenha aspas.

O arquivo `.env` é local e privado. Ele está listado no `.gitignore` para evitar que seja enviado ao Git. **Nunca faça commit ou upload do seu `.env`.** O arquivo seguro para compartilhar é somente `.env.example`, que contém marcadores sem credenciais reais.

## 3. Gerar seu token MCP

Crie um segredo aleatório forte. Não use seu nome, data de nascimento, senha ou uma palavra fácil de adivinhar.

**Windows (PowerShell), com Python instalado:**

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

**macOS/Linux:**

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

Copie o resultado e cole no campo `MCP_ACCESS_TOKEN` do seu `.env` para uso local. Na hospedagem, cadastre exatamente o mesmo valor como variável secreta `MCP_ACCESS_TOKEN`.

Guarde o token em um gerenciador de senhas. Se acreditar que ele foi exposto, gere outro e atualize a variável na hospedagem e no cliente MCP.

## 4. Hospedar gratuitamente no Render

O repositório inclui `render.yaml`, que descreve o serviço para o Render. O Render fornece um endereço HTTPS para o serviço.

### Criar o serviço

1. Crie uma conta ou entre em [render.com](https://render.com/).
2. No painel, selecione **New + → Blueprint**.
3. Conecte sua conta GitHub e escolha seu repositório com este projeto.
4. Selecione a branch que contém o arquivo `render.yaml` na raiz (normalmente `main`).
5. O Render deve identificar o Blueprint e mostrar o serviço `garmin-mcp`.
6. Nos campos de variáveis de ambiente, preencha:
   - `GARMIN_PERSONAL_API_KEY`: sua chave pessoal Garmin.
   - `MCP_ACCESS_TOKEN`: o token aleatório que você gerou.
7. Clique em **Deploy Blueprint** e aguarde o serviço ficar com status **Live**.

**Não coloque as credenciais no GitHub.** Elas devem ser inseridas diretamente nos campos de variáveis de ambiente do Render. O `render.yaml` declara essas variáveis como segredos não sincronizados com o repositório.

### Seu endereço MCP

Quando o Render publicar o serviço, ele mostrará um domínio parecido com:

```text
https://NOME-DO-SEU-SERVICO.onrender.com
```

O endpoint MCP é esse domínio seguido de `/mcp`:

```text
https://NOME-DO-SEU-SERVICO.onrender.com/mcp
```

Use o endereço gerado para **sua própria instância**, não o endereço de outra pessoa.

### Sobre o plano gratuito

O plano gratuito do Render pode suspender o serviço após inatividade. A primeira chamada depois da suspensão pode demorar enquanto a instância volta a iniciar. Isso não significa necessariamente que a conexão esteja quebrada. Consulte [a documentação de planos do Render](https://render.com/docs/free) para limites e condições atuais, que podem mudar.

## 5. Conectar a uma IA

A conexão depende do produto, do plano contratado, da interface disponível e dos métodos de autenticação aceitos por cada cliente MCP. Em todos os casos, use o endpoint HTTPS da sua própria instância e o token MCP como Bearer. **Nunca forneça sua chave Garmin à IA.**

### Muse AI (Meta)

O fluxo abaixo foi confirmado pelo funcionamento deste projeto com o Muse:

1. Peça ao Muse para criar um conector personalizado para um servidor MCP remoto.
2. Informe a URL completa do endpoint, terminando em `/mcp`.
3. Informe que o transporte é **Streamable HTTP** e a autenticação é **API key via Bearer**.
4. O Muse deve validar o endpoint e oferecer um fluxo seguro para cadastrar a credencial.
5. Na tela de credencial/API key, insira seu `MCP_ACCESS_TOKEN` — não a chave Garmin.
6. Depois de conectar, peça ao Muse para listar/revisar as ferramentas e testar primeiro `ping` e `get_recent_activities`.

Prompt inicial sugerido para o Muse:

```text
Quero conectar um servidor MCP remoto chamado Garmin Connect.
Endpoint: https://SEU-SERVICO.onrender.com/mcp
Transporte: Streamable HTTP.
Autenticação: API key via Authorization: Bearer.
Valide o endpoint e, se compatível, disponibilize um fluxo seguro para cadastrar meu token MCP. Não solicite nem armazene minha chave pessoal Garmin; ela permanece somente no servidor.
```

A interface e os nomes dos menus do Muse podem mudar. Se o produto ou sua conta não oferecer conectores personalizados, consulte a documentação/suporte do Muse.

### Claude (Anthropic)

O Claude oferece conectores personalizados/remotos em determinadas experiências e planos. A disponibilidade de conectores MCP e os métodos de autenticação aceitos podem variar entre Claude.ai, Claude Desktop, planos e versões.

1. Consulte a documentação oficial de conectores MCP do Claude: [Anthropic Support](https://support.anthropic.com/) e [Claude MCP documentation](https://docs.anthropic.com/).
2. Verifique se a sua versão permite adicionar um servidor MCP remoto por Streamable HTTP e configurar um cabeçalho Bearer/API key.
3. Se a interface oferecer autenticação por token ou cabeçalho customizado, use `Authorization: Bearer SEU_MCP_ACCESS_TOKEN`.
4. Se exigir OAuth e não permitir Bearer/API key, esta versão do servidor não se conecta diretamente por esse fluxo. Não cole o token em uma conversa para contornar a limitação.

Não presumimos que todos os clientes Claude aceitem a mesma configuração. Confirme os requisitos da versão que você utiliza antes de configurar.

### ChatGPT (OpenAI)

O suporte a servidores MCP personalizados depende do plano e do workspace. A documentação oficial atual da OpenAI descreve conexões MCP personalizadas principalmente para workspaces **ChatGPT Business e Enterprise/Edu**, via web, com permissões administrativas e configuração do servidor. A disponibilidade pode mudar; confira a documentação antes de começar.

1. Consulte: [Conectar servidores MCP personalizados no ChatGPT](https://help.openai.com/pt-br/articles/12584461-connecting-custom-mcp-servers-in-chatgpt).
2. Verifique se seu plano/workspace permite criar um app ou conector MCP personalizado.
3. Na área de Plugins/Apps indicada pela documentação, adicione um servidor MCP personalizado.
4. Informe a URL HTTPS completa terminada em `/mcp`.
5. Configure a autenticação compatível com Bearer/API key, se oferecida pela interface.
6. Revise as ferramentas detectadas e teste as chamadas de leitura.

**Importante:** a conexão direta com MCP personalizado não está disponível em todos os planos individuais do ChatGPT. Se a sua conta não mostrar a opção, isso é uma limitação de disponibilidade do produto/plano, não um erro deste servidor. Não confunda a conexão de um MCP remoto com a instalação de um GPT personalizado ou com o uso de um conector nativo.

### Outros clientes MCP

Qualquer cliente que suporte **MCP Streamable HTTP remoto** e consiga enviar `Authorization: Bearer <token>` pode, em princípio, conectar-se. Consulte a documentação do cliente para configurar:
- URL: `https://SEU-SERVICO.onrender.com/mcp`
- Transporte: Streamable HTTP
- Cabeçalho: `Authorization: Bearer SEU_MCP_ACCESS_TOKEN`

A compatibilidade precisa ser testada com o cliente escolhido. Nem todo aplicativo que oferece ferramentas ou integrações suporta servidores MCP remotos.

## Execução local

A hospedagem remota não é obrigatória para testes locais. Com Python 3.11+ instalado, abra o terminal na pasta do projeto.

**Windows (PowerShell):**

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
# Edite .env e preencha suas duas credenciais
python server.py
```

O servidor local fica em:

```text
http://127.0.0.1:8000/mcp
```

O servidor exige o cabeçalho Bearer também localmente. Para conectar um cliente externo pela internet, não basta usar localhost: hospede o serviço em um ambiente acessível por HTTPS ou use um túnel seguro compatível com o cliente.

## Limitações conhecidas

- A disponibilidade e o formato dos dados dependem da Garmin Personal API e da conta do usuário.
- Algumas métricas podem não existir para todos os dispositivos, atividades ou dias.
- Dados de musculação podem não identificar exercícios individuais com precisão.
- O FIT pode conter muitos registros; use a paginação para respostas grandes.
- O servidor atual é somente leitura: não cria, edita nem exclui atividades no Garmin Connect.
- Não calcula Training Readiness, Training Status ou Training Load.
- O plano gratuito de hospedagem pode apresentar cold start e limites de uso.
- Compatibilidade de clientes de IA varia por plano, produto e versão.

## Privacidade e segurança

- Cada usuário deve hospedar sua própria instância e usar suas próprias credenciais.
- Nunca compartilhe `.env`, `GARMIN_PERSONAL_API_KEY` ou `MCP_ACCESS_TOKEN`.
- Não envie credenciais em issues, pull requests, vídeos, capturas de tela ou conversas com IA.
- Não inclua dados FIT, exports do Garmin ou informações pessoais no repositório.
- Use um token MCP longo, aleatório e exclusivo. O token é uma senha de acesso ao seu servidor.
- Se uma credencial vazar, revogue/regenere-a quando possível e atualize as variáveis secretas.
- Conecte somente clientes e servidores em que confia. Dados de saúde e atividade são pessoais.

## Contribuições

Sugestões, correções e novas ferramentas são bem-vindas por meio de Issues e Pull Requests. Não inclua credenciais nem dados pessoais nos exemplos ou testes.

Este projeto é independente e não é afiliado, patrocinado ou oficialmente mantido pela Garmin, OpenAI, Anthropic ou Meta. Garmin e Garmin Connect são marcas de seus respectivos proprietários.

---

**Links úteis**
- Repositório: https://github.com/gabeenoob/garmin-mcp
- Garmin Connect Developer Program: https://developer.garmin.com/gc-developer-program/
- Render: https://render.com/
- Render Free: https://render.com/docs/free
- OpenAI — MCP personalizado: https://help.openai.com/pt-br/articles/12584461-connecting-custom-mcp-servers-in-chatgpt
- Anthropic — documentação: https://docs.anthropic.com/
