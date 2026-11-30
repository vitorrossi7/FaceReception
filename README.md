# FaceReception

Sistema local de recepção para demonstração de ADS. Uma recepcionista cadastra visitantes, agenda visitas, registra entradas e saídas e consulta o histórico. Anfitriões acompanham os próprios agendamentos e visitas. Administradores gerenciam contas, departamentos e auditoria.

## Acessar o sistema online

No painel do Render, abra o serviço do FaceReception. Quando o status estiver **Live**, clique no endereço HTTPS `.onrender.com` exibido no topo. Use o endereço principal para entrar na recepção, acrescente `/totem` para abrir o totem de visitantes ou `/docs` para consultar a API.

Entre com o e-mail e a senha da conta criada no servidor. O banco online é separado do banco local.

## Instalar e iniciar localmente

Use Python 3.11 ou superior. A versão verificada foi Python 3.14.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp .env.example .env
python -m app.cli criar-usuario --nome "Ana Administradora" --email ana@example.com --perfil admin
python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --reload
```

No Windows, ative o ambiente com `.venv\Scripts\activate`. O comando de criação pede a senha no terminal, sem gravá-la no histórico de comandos. O exemplo usa endereços fictícios. Se a porta estiver ocupada pelo protótipo antigo, pare o servidor antigo ou escolha outra porta.

Se esta for a pasta local em que já foi criada a conta de demonstração, inicie o Uvicorn e entre com o usuário `admin` e a senha `admin`. Em uma instalação nova, crie a conta pelo comando acima e entre com o e-mail escolhido.

A interface abre em `http://localhost:8000/`, o totem em `/totem` e a documentação da API em `/docs`. O SQLite é inicializado ao criar o primeiro usuário ou iniciar a API. `.env.example` configura o caminho do banco, a validade das sessões, o fuso operacional e a opção de simulação. A API registra horários em UTC e calcula o dia operacional pelo fuso configurado. A interface exibe horários no fuso do navegador. Para a demonstração, use o mesmo fuso nos dois.

## Publicar online

Use o GitHub para versionar o código e conecte o repositório a um serviço web Python com HTTPS, como o Render. O GitHub Pages serve arquivos estáticos. A interface, o login e o totem desta aplicação são servidos pelo FastAPI.

| Configuração do serviço | Valor |
| --- | --- |
| Comando de build | `python -m pip install -r requirements.txt && python scripts/setup.py` |
| Comando de inicialização | `python -m uvicorn app.main:create_app --factory --host 0.0.0.0 --port "$PORT"` |
| Verificação de saúde | `/health` |
| Disco persistente | `/var/data` |
| Variável `FACERECEPTION_DATABASE_PATH` | `/var/data/facereception.sqlite3` |
| Variável `FACERECEPTION_FACIAL_HABILITADO` | `true` para habilitar a câmera |

No Render, o disco persistente exige um serviço pago. Para habilitar a biometria, gere uma chave Fernet exclusiva para a hospedagem conforme a seção de reconhecimento facial e salve-a como segredo `FACERECEPTION_CHAVE_BIOMETRICA` no serviço. Preserve a chave entre implantações. O `.env` e o banco usados localmente ficam fora do repositório.

Após a primeira implantação, abra **Shell** no painel do serviço e crie o administrador:

```sh
python -m app.cli criar-usuario --nome Administrador --email seu-email@exemplo.com --perfil admin
```

Substitua o endereço pelo seu e-mail e informe uma senha exclusiva para a hospedagem quando o terminal pedir. Use o e-mail para entrar pela URL HTTPS e abra `/totem` para testar a permissão de câmera e a opção **Cadastrar meu rosto**.

## Roteiro de demonstração

1. Entre como **Ana Administradora** e abra **Administração**. Cadastre o departamento **Laboratório de Sistemas**, uma conta de anfitriã **Bia Lima** e uma conta de recepcionista **Caio Alves**.
2. Saia e entre como Caio. Em **Cadastro**, cadastre **Lia Nunes**. Os contatos são opcionais.
3. Em **Agendamentos**, busque Lia, selecione Laboratório de Sistemas e Bia, informe início e fim de hoje e use **Demonstração de ADS** como finalidade.
4. No **Painel**, confirme a entrada na lista de próximas chegadas e confira a contagem de presentes.
5. No **Painel**, registre a saída na lista de pessoas presentes. Em **Histórico**, filtre por período ou visitante e exporte o CSV.
6. Para demonstrar o **Totem**, use um segundo agendamento cujo intervalo inclua a hora atual. Copie o código em **Agendamentos** e entregue somente à pessoa correspondente. No totem, informe o código e confirme a entrada. Sem código válido, a recepção pode identificar a pessoa e lançar uma visita avulsa.
7. Entre como Bia para verificar que a conta mostra somente os agendamentos e visitas vinculados a ela. Use a conta de Ana para consultar a auditoria.

Ao reagendar, o sistema gera um novo código. Agendamentos cancelados continuam disponíveis no filtro de situação. O check-in pelo totem exige o horário agendado. A recepção pode confirmar uma chegada antecipada ou atrasada pelo painel operacional. Um visitante desativado não pode iniciar nova visita e sua saída ainda pode ser registrada.

## Limpar os dados da demonstração

Em **Administração → Exclusão de dados**, clique em **Excluir todos os dados** e digite `EXCLUIR TODOS OS DADOS` para confirmar. A limpeza é permanente e inclui visitantes, biometrias, solicitações, departamentos, agendamentos, visitas e auditoria anterior. As contas e sessões continuam disponíveis, e a auditoria registra quem executou a limpeza.

## Ativar reconhecimento facial com câmera

A instalação padrão oferece o fluxo manual, com câmera e gravação biométrica desabilitadas. Para demonstrar o reconhecimento com participantes que autorizaram o cadastro:

```sh
python scripts/setup.py
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Guarde a chave gerada em `FACERECEPTION_CHAVE_BIOMETRICA` no arquivo local `.env`, defina `FACERECEPTION_FACIAL_HABILITADO=true` e reinicie a API. Mantenha a chave fora do Git e separada de cópias do banco. Use a mesma chave nas reinicializações. Defina o prazo de retenção com `FACERECEPTION_RETENCAO_BIOMETRICA_DIAS` antes de cadastrar.

1. Em **Cadastro**, abra **Biometria** para uma pessoa ativa. Confirme a autorização e cadastre o rosto com uma foto JPG, PNG ou WebP ou com três capturas da câmera. A foto é analisada no navegador.
2. Agende uma visita cujo intervalo inclua a hora atual. Ao abrir o **Totem**, permita o acesso à câmera. A leitura começa automaticamente. A prévia horizontal fica centralizada no topo, com uma moldura que acompanha o rosto. O painel **Entrada por código** fica logo abaixo. Confira o nome, o departamento e o andar e clique em **Confirmar entrada**. O andar pode ser configurado em **Administração → Departamentos** (0 indica térreo).
3. No **Painel**, confira a presença. Em **Histórico**, a visita aparece com o método `facial`. Sem correspondência conclusiva ou sem um agendamento elegível, use o código ou procure a recepção.
4. Se o rosto não for reconhecido, use **Cadastrar meu rosto**, informe o e-mail e envie três capturas. Em **Cadastro → Cadastros solicitados no totem**, a recepção confere a identidade presencialmente e aprova a solicitação quando há um único cadastro ativo com aquele e-mail. Solicitações pendentes expiram em 24 horas.
5. Em **Cadastro → Biometria**, use **Revogar biometria** para excluir as amostras. Desativar o visitante também as remove. A autorização, o operador e o prazo ficam associados ao registro durante a retenção. Ações de cadastro, revogação e desativação ficam na auditoria.

A face-api.js gera descritores no navegador a partir de quadros da câmera. A API recebe somente os descritores, criptografa as amostras com Fernet e faz a comparação por distância euclidiana. Nenhuma foto é enviada ou salva. O totem só exibe nome, horário e destino depois de uma correspondência conclusiva e de um único agendamento válido. A confirmação usa um comprovante protegido com 90 segundos de validade e revalida o cadastro e a visita. Amostras vencidas deixam de participar imediatamente e são removidas na inicialização e a cada hora. A política de retenção deve abranger também os backups.

O modo demonstrativo continua disponível com `FACERECEPTION_SIMULAR_FACIAL=true`. Usa o comparador original com vetores fictícios e registra `facial_simulado`. Ele permite demonstrar ausência de rosto, múltiplos rostos, câmera indisponível e identificação inconclusiva sem coletar dados biométricos. O reconhecimento da câmera é para recepção assistida em localhost ou HTTPS. O modelo detecta rostos em imagens e não verifica vivacidade.

## Arquitetura e dados

- `app/routers/` organiza autenticação, visitantes, administração, agendamentos, visitas, relatórios e totem.
- `app/models.py`, `app/database.py` e `app/operations.py` concentram entidades, inicialização, transações e auditoria. O SQLite usa chaves estrangeiras, unicidade do agendamento por visita e índice único parcial para impedir visitas simultâneas do mesmo visitante.
- `app/security.py` usa Argon2id e sessões revogáveis com expiração. O banco armazena o hash do token. A sessão da interface permanece na mesma aba ao alternar entre a recepção e o totem, até expirar ou até clicar em **Sair**.
- `app/web/` contém a interface. Ela usa a API real, reutiliza a base visual do Rosto e usa seu comparador nos cenários fictícios.
- A referência **FaceReception v1.0** forneceu a base FastAPI/SQLModel, a CLI, as contas, a gestão de visitantes e os testes iniciais. O banco usa a versão de esquema 4. A atualização da versão 3 adiciona as solicitações e o andar, com 1º andar como padrão para departamentos já cadastrados. Na atualização da versão 2, a tabela biométrica antiga só é substituída depois de confirmar que está vazia. Antes de iniciar sobre um banco existente, pare a aplicação, faça uma cópia do banco e teste nela usando `FACERECEPTION_DATABASE_PATH`. Bancos da referência v1 permanecem separados e são recusados pelo verificador de esquema.

## Protótipo Rosto

O protótipo original roda separadamente para demonstração local. Baixe a biblioteca e os modelos e use a porta 8080 para evitar conflito com o FaceReception:

```sh
python3 scripts/setup.py
python3 server.py --port 8080
```

Abra `http://localhost:8080/`. Cadastre uma pessoa pelo nome com três imagens e use outra imagem ou a câmera para testar o reconhecimento. Os nomes, as imagens JPEG e os descritores ficam no IndexedDB do navegador, vinculados ao endereço e ao perfil usados. Esses cadastros permanecem no protótipo. A ferramenta `node scripts/evaluate.mjs /caminho/conjunto-local.json` compara as regras de correspondência com um conjunto de descritores preparado separadamente. Os testes automatizados do comparador cobrem cenários sintéticos.

## Testes

```sh
python -m pytest -q
node --test tests/matcher.test.mjs
node --check app/web/reception.mjs
```

A suíte cria bancos temporários e usa contas e visitantes fictícios. Verifica login, expiração, revogação, autorização, gestão de visitantes, restrições do banco, agendamento, acesso por ID, concorrência de entradas, saída, auditoria, relatórios, identificação simulada, criptografia, revogação, expiração biométrica e atualização de uma cópia do banco.
