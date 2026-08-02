# Auto-resposta do Messenger para várias Páginas do Facebook

Este projeto responde automaticamente, com uma mensagem pré-definida, sempre
que uma das suas Páginas do Facebook recebe uma mensagem nova pelo Messenger.

Ele usa **exclusivamente a API oficial da Meta** (Messenger Platform), então
funciona dentro das regras do Facebook e não corre risco de bloqueio por uso
indevido — diferente de scripts que tentam automatizar perfis pessoais
simulando login, que violam os Termos de Uso e podem banir a conta.

> Importante: isso só funciona com **Páginas do Facebook** (perfil de
> negócio/empresa). A Meta não libera automação de mensagens para perfis
> pessoais.

---

Ele inclui um **painel web** com a cara do Messenger, pra você mesmo (ou
qualquer pessoa da sua equipe) cadastrar as páginas e a mensagem automática
sem precisar editar arquivo nenhum na mão.

---

## Como funciona

1. Você cria um App no Meta for Developers e conecta suas Páginas a ele.
2. Você configura um "Webhook" apontando pra este servidor. Toda vez que
   uma Página receber mensagem, a Meta avisa este servidor.
3. O servidor identifica de qual Página veio a mensagem e responde com a
   mensagem cadastrada pra ela (ou a mensagem padrão, se não tiver uma
   específica).
4. Você gerencia tudo isso (quais páginas, tokens e mensagens) pelo painel
   web, em `http://localhost:5000` (ou o domínio do seu servidor).

---

## Passo a passo da configuração na Meta

1. Acesse https://developers.facebook.com/apps e crie um App do tipo
   **"Negócios" (Business)**.
2. Dentro do App, adicione o produto **"Messenger"**.
3. Em "Messenger > Configurações da API", na seção **"Gerar tokens de
   acesso"**, conecte cada uma das suas Páginas e gere um **Page Access
   Token** para cada uma. Guarde esses tokens — eles vão para o
   `config/pages.json`.
4. Pegue o **Page ID** de cada Página (aparece em "Sobre" da própria Página,
   ou na tela de geração do token).
5. Ainda em "Messenger > Configurações da API", na seção **"Webhooks"**,
   clique em "Adicionar URL de callback":
   - **URL de callback**: o endereço público do seu servidor + `/webhook`
     (ex.: `https://seu-dominio.com/webhook`).
   - **Verify Token**: qualquer senha que você inventar — precisa ser
     idêntica ao valor de `VERIFY_TOKEN` no seu `.env`.
   - Marque o campo **`messages`** na lista de assinaturas (webhook fields).
6. Assine o webhook para cada Página que você quer que use o auto-responder.
7. Se o App ainda estiver em modo de desenvolvimento, garanta que seu
   usuário tem papel de administrador/testador nele para poder testar via
   Messenger.

---

## Rodando localmente (com Claude Code / terminal)

```bash
cd fb-messenger-autoresponder
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env            # depois edite o .env com seus valores

python app.py
```

O servidor sobe em `http://localhost:5000`. Ao abrir esse endereço no
navegador, você cai na tela de login do painel — use a senha que você
definiu em `ADMIN_PASSWORD` no `.env` (se não definiu nenhuma, o terminal
mostra uma senha temporária gerada automaticamente, procure por uma linha
`WARNING` no log).

### Usando o painel

Depois de logar, você vê duas seções:

- **Mensagem padrão**: o texto enviado automaticamente pra qualquer página
  que não tenha uma mensagem própria. Edite e clique em "Salvar mensagem
  padrão".
- **Suas páginas**: clique em **"+ Nova página"** e preencha:
  - **Apelido**: um nome só pra você identificar a página na lista (ex.:
    "Loja Centro").
  - **Page ID** e **Page Access Token**: os dados gerados no passo 3 do
    "Passo a passo da configuração na Meta" abaixo.
  - **Mensagem personalizada** (opcional): se quiser que só essa página
    responda com um texto diferente do padrão. Deixe em branco pra usar a
    mensagem padrão.

Pra editar ou remover uma página, use os ícones de lápis e lixeira no
cartão dela. Tudo o que você salva no painel é gravado automaticamente em
`config/pages.json` e já vale pra próxima mensagem recebida — não precisa
reiniciar o servidor.

### Testando o webhook localmente

A Meta exige uma URL **pública com HTTPS** para o webhook — `localhost`
sozinho não funciona. Para testar antes de colocar em um servidor de
verdade, exponha sua porta local com uma ferramenta como o `ngrok`:

```bash
ngrok http 5000
```

Use a URL HTTPS que o ngrok gerar (ex.: `https://abcd1234.ngrok.app/webhook`)
como "URL de callback" no passo 5 acima.

---

## Colocando em produção

Para deixar rodando de forma permanente (não só enquanto seu terminal está
aberto), suba este projeto em um servidor com IP/domínio público e HTTPS —
por exemplo uma VPS pequena, Render, Railway, Fly.io, etc. — e rode com:

```bash
gunicorn -w 2 -b 0.0.0.0:5000 app:app
```

Depois, atualize a "URL de callback" no painel da Meta para apontar pro
domínio definitivo.

---

## Configurando as mensagens

O jeito recomendado é usar o painel web (seção acima). Por trás dos panos,
ele lê e grava tudo em `config/pages.json` — um exemplo do formato está em
`config/pages.example.json`, caso você prefira editar manualmente:

```json
{
  "page_id": "111111111111111",
  "apelido": "Loja Centro",
  "access_token": "SEU_PAGE_ACCESS_TOKEN",
  "message": null
}
```

- Se `"message"` for `null` (ou o campo for omitido), a Página usa a
  mensagem padrão.
- Se você quiser uma mensagem diferente só para aquela Página, escreva o
  texto no lugar do `null`.

Você pode ter quantas Páginas quiser, misturando páginas com mensagem
padrão e páginas com mensagem própria.

---

## Segurança

- O painel fica protegido por senha (`ADMIN_PASSWORD` no `.env`) — defina
  uma senha forte antes de colocar o servidor em produção, principalmente
  se ele tiver endereço público. Sem isso, qualquer pessoa com o link
  poderia ver e trocar seus tokens de acesso.
- Nunca compartilhe seus `access_token` nem o conteúdo de `config/pages.json`
  — os arquivos `.env`, `config/pages.json` e `config/settings.json` já
  estão no `.gitignore` para não irem parar num repositório Git por engano.
- Preencher `APP_SECRET` no `.env` é recomendado: o servidor passa a
  validar a assinatura de cada webhook recebido, garantindo que ele
  realmente veio da Meta.

---

## Limitações a saber

- A Meta impõe a **janela de 24 horas**: fora de casos específicos
  (respostas a mensagens recebidas dentro das últimas 24h), o envio de
  mensagens é restrito a templates aprovados. O auto-responder deste
  projeto responde dentro da janela normal de atendimento, então está
  dentro da regra padrão.
- Mensagens automáticas em excesso, ou que pareçam spam para quem
  recebe, podem gerar reclamações e afetar a reputação da Página junto à
  Meta — use um texto claro avisando que é uma resposta automática e que
  um atendente humano vai continuar a conversa.
