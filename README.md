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
| `get_garmin_coach_week` | Consulta planos ativos e a programação de treinos do Garmin Coach para uma data de referência. |

> **Experimental:** esta ferramenta depende de um endpoint que a Garmin não expõe na Personal API e atualmente retorna HTTP 404. Ela fica no código para o caso de a Garmin liberar o acesso; os treinos do Garmin Coach continuam visíveis no aplicativo Garmin Connect.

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

A chave usada por este projeto é a **Garmin Connect Personal API key** — não é a senha da sua conta Garmin, nem um token de acesso MCP. A API Pessoal é destinada ao acesso individual aos próprios dados, não a um serviço comercial multiusuário. Cada pessoa gera sua própria chave.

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

A documentação atual da Anthropic informa que conectores personalizados via MCP remoto estão disponíveis no Claude (incluindo planos Free, Pro, Max, Team e Enterprise, com limites que variam). O Claude aceita API key enviada como Bearer.

1. No Claude, abra **Settings → Connectors** (em algumas interfaces: **Customize → Connectors**).
2. Clique em **Add custom connector**.
3. Informe o endereço completo da sua instância, incluindo `/mcp`: `https://SEU-SERVICO.onrender.com/mcp`.
4. Em autenticação, selecione **API key**.
5. Em **Send as**, selecione **Authorization: Bearer**.
6. Cole seu `MCP_ACCESS_TOKEN` no campo seguro e clique em **Add**.
7. Habilite o conector na conversa e teste primeiro `ping` e `get_recent_activities`.

A interface pode mudar. Siga o guia oficial atualizado: [Get started with custom connectors using remote MCP](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp).

### ChatGPT (OpenAI)

O ChatGPT oferece conexão com servidores MCP personalizados em workspaces compatíveis, mas há uma limitação importante para este projeto: a documentação da interface do ChatGPT lista autenticação OAuth (e opções sem autenticação/mista), não um campo genérico para cadastrar uma API key Bearer estática como a usada por este servidor.

Por isso, **a conexão direta pelo ChatGPT não está garantida com a configuração atual**. Não remova a autenticação do servidor para tentar contornar isso: ela protege seus dados Garmin.

- Consulte a disponibilidade e os requisitos oficiais: [Conectar servidores MCP personalizados no ChatGPT](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt).
- A conexão é feita pelo ChatGPT na web e depende do plano e das permissões do workspace (Business e Enterprise/Edu, conforme a documentação atual).
- Para conectar diretamente pelo ChatGPT, o servidor precisaria de um método de autenticação compatível com a interface, como OAuth. OAuth não está implementado neste projeto atualmente.

**Alternativa:** usar o servidor pela OpenAI API/Responses API em uma aplicação própria que consiga fornecer a credencial de autorização no campo de MCP apropriado. Isso exige desenvolvimento e não é a instalação simples descrita neste guia.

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

## Erro 500 ao gerar o token em hospedagem na nuvem (proxy opcional)

Em alguns provedores de nuvem, o endpoint de token da Garmin Personal API retorna HTTP 500 mesmo com uma chave válida, dependendo do IP de saída da hospedagem. Se isso acontecer com a sua instância (o `ping` falha na autenticação e os logs mostram HTTP 500 na chamada de token), você pode rotear só essa chamada por um proxy simples, por exemplo um Cloudflare Worker gratuito:

1. Crie um Worker com o código abaixo.
2. Cadastre nele dois segredos: `GARMIN_PERSONAL_API_KEY` (a sua chave) e `PROXY_SECRET` (um segredo aleatório forte, inventado por você).
3. No servidor MCP, defina `GARMIN_TOKEN_PROXY_URL` com a URL do Worker terminada em `/token` e `GARMIN_TOKEN_PROXY_SECRET` com o mesmo valor de `PROXY_SECRET`.

```js
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method !== "POST" || url.pathname !== "/token") {
      return new Response("Not found", { status: 404 });
    }
    const supplied = request.headers.get("X-Proxy-Secret") || "";
    const expected = env.PROXY_SECRET || "";
    let diff = supplied.length ^ expected.length;
    for (let i = 0; i < Math.max(supplied.length, expected.length); i++) {
      diff |= (supplied.charCodeAt(i) || 0) ^ (expected.charCodeAt(i) || 0);
    }
    if (!expected || diff !== 0) {
      return new Response("Unauthorized", { status: 401 });
    }
    const garmin = await fetch(
      "https://personal.connectapi.garmin.com/personalapitoken-service/personal-api/personal-api-key/token",
      { method: "POST", headers: { Authorization: `ApiKey ${env.GARMIN_PERSONAL_API_KEY}` } }
    );
    return new Response(await garmin.text(), {
      status: garmin.status,
      headers: { "Cache-Control": "no-store" },
    });
  },
};
```

Sem essas variáveis, o servidor chama a Garmin diretamente, como antes. O proxy só transporta a geração do token; os dados continuam vindo direto da Garmin para o seu servidor. Nunca coloque a sua chave no código do Worker nem no repositório: ela fica só nos segredos do Worker e nas variáveis do servidor.

## Enviar treinos ao relógio

Duas rotas, nesta ordem de preferência:

### 1. Oficial: Training API (recomendada)

Com um app aprovado no Garmin Connect Developer Program (tier Starter), o servidor cria treinos estruturados de corrida com alvo de frequência cardíaca, agenda no calendário, edita, desagenda e exclui — tudo pela API oficial, sem guardar a senha da sua conta.

Ferramentas: `create_running_workout`, `schedule_workout`, `get_scheduled_workouts`, `unschedule_workout`, `get_workout`, `update_running_workout`, `delete_workout` e `get_user_permissions`.

Para ativar na sua instância:

1. No portal de desenvolvedores da Garmin, crie um app de avaliação com as APIs Training (e Activity/Health se quiser) e redirect URI `https://SEU-SERVIDOR/oauth/callback`.
2. Cadastre `GARMIN_CLIENT_ID` e `GARMIN_CLIENT_SECRET` nas variáveis secretas do servidor.
3. Abra `https://SEU-SERVIDOR/oauth/start`, autorize na tela da Garmin deixando **Workout Import** ligado.
4. Cadastre o token exibido como `GARMIN_REFRESH_TOKEN`. Ele dura cerca de 90 dias com rotação automática; se expirar, repita a autorização.

O treino agendado sincroniza para o relógio quando você abre o aplicativo Garmin Connect. Treinos criados pelo Garmin Coach são gerenciados pela Garmin: este servidor lê e altera os treinos que ele próprio criou/agendou.

### 2. Não oficial: login da conta (opcional, desligada por padrão)

A Personal API da Garmin é somente leitura. Como alternativa para quem não tem app aprovado, há ferramentas opcionais (`list_workouts`, `push_workout_to_device`) usando a biblioteca comunitária `garminconnect`, ativadas apenas se você definir `GARMIN_EMAIL` e `GARMIN_PASSWORD` nas variáveis secretas da sua instância. Entenda os riscos: caminho não oficial, fora dos termos da API oficial, endpoints internos podem mudar sem aviso e a senha da conta passa a existir como segredo na hospedagem. Sem essas variáveis, nada disso roda.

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

## Encontrou um problema? Conta pra gente

Este projeto é mantido por uma pessoa só e testado em uso real, então erros acontecem — principalmente em hospedagem na nuvem, limites de consulta da Garmin e mudanças nos endpoints dela.

Se algo não funcionar para você, abra uma issue em https://github.com/gabeenoob/garmin-mcp/issues contando:

- o que você tentou fazer e em qual hospedagem (Render, local, outra);
- a mensagem de erro completa (sem nenhuma chave, token ou senha);
- o que você esperava que acontecesse.

Críticas e sugestões também são bem-vindas no mesmo lugar. Eu leio tudo e respondo conforme consigo — relatos bem descritos viram correção no código e melhoria nesta documentação.
