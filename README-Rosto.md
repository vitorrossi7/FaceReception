# Rosto — sistema de reconhecimento facial

Aplicação local para cadastrar pessoas com **apenas o nome e três imagens faciais**, reconhecer um rosto e exibir o nome correspondente. Quando não encontra correspondência segura, informa **“Rosto não reconhecido”** e oferece um botão para iniciar um novo cadastro. Não solicita e-mail, telefone, CPF, endereço ou outras informações pessoais.

Implementação desenvolvida do zero a partir dos requisitos da proposta. Referência fornecida: https://github.com/letambani/reconhecimentofacial e https://letambani.github.io/reconhecimentofacial/. Os links não puderam ser acessados durante o desenvolvimento; nenhum código desse projeto foi copiado.

## Tecnologias

- HTML, CSS e JavaScript com módulos ES, sem framework e sem etapa de build.
- face-api.js **0.22.2**, executada no navegador: Tiny Face Detector, pontos faciais (68 pontos, versão tiny) e rede de descritores faciais com 128 dimensões.
- IndexedDB para persistir nomes, imagens JPEG e descritores no próprio navegador.
- Python **3.10 ou superior**, biblioteca padrão, para instalação dos recursos e servidor HTTP local.
- Node.js **18 ou superior**, opcional, apenas para executar os testes da comparação facial.

## Instalação

Na pasta do projeto, com Python instalado e conexão com a internet:

```sh
python3 scripts/setup.py
python3 server.py
```

No Windows, pode ser necessário substituir `python3` por `py`.

Abra **http://localhost:8000** em um navegador atualizado (Chrome, Edge ou Firefox). Autorize a câmera quando solicitado. Para encerrar o servidor, pressione `Ctrl+C`.

Para outra porta:

```sh
python3 server.py --port 8080
```

O instalador baixa a biblioteca JavaScript e os pesos públicos para `app/vendor` e `app/models`. Não instala pacotes Python. Após o download, a aplicação funciona sem conexão à internet. Se o download falhar, execute novamente o instalador antes de iniciar o uso. A biblioteca tem versão fixa, os pesos vêm de um commit específico do repositório oficial e todos os arquivos são verificados por SHA-256. Recursos de terceiros mantêm suas respectivas licenças; consulte https://github.com/justadudewhohacks/face-api.js (MIT).

Não abra `index.html` diretamente por `file://`; use o servidor local. A câmera requer localhost ou HTTPS. O servidor escuta apenas em `127.0.0.1`.

## Uso

### Cadastrar uma pessoa

1. Clique em **Ativar câmera** ou **Selecionar imagem**.
2. Preencha **Nome**.
3. Deixe somente a pessoa a cadastrar no enquadramento. Na câmera, use a moldura e a instrução exibida abaixo da imagem. Clique em **Adicionar imagem atual**.
4. Mude levemente a posição do rosto ou selecione outra foto e repita até adicionar **3 imagens**. Não use a mesma foto repetidamente.
5. Revise as miniaturas. Use **Remover** abaixo de uma foto para substituí-la sem perder as demais. Clique em **Salvar cadastro**. O nome aparecerá em **Pessoas cadastradas**.

Use fotos nítidas, com boa iluminação, rosto visível e sem acessórios que o ocultem. O sistema rejeita imagens sem rosto, com mais de um rosto, rosto muito pequeno, imagens praticamente repetidas e amostras que parecem ser de pessoas diferentes. JPG, PNG e WebP são aceitos, até 10 MB por arquivo. Imagens são reduzidas a até 960 pixels no maior lado antes da análise e do armazenamento.

### Reconhecer um rosto

1. Ative a câmera ou selecione uma foto com um único rosto.
2. Clique em **Reconhecer rosto**. Na câmera, a análise usa o quadro do momento do clique; não é uma identificação contínua.
3. O sistema apresenta **Rosto reconhecido: Nome** quando há uma correspondência segura.
4. Caso contrário, mostra **Rosto não reconhecido** e o botão **Cadastrar este rosto**, que direciona ao formulário. O cadastro ainda requer o nome e as três imagens.

### Buscar e editar um cadastro

Use **Buscar por nome** para filtrar a lista, inclusive digitando sem acentos. Em **Editar**, altere o nome ou troque fotos removendo apenas as amostras desejadas. Clique em **Salvar alterações** ou **Cancelar edição**. As fotos ficam no navegador para que possam ser revisadas durante a edição.

### Excluir um cadastro

Clique em **Excluir** ao lado do nome e confirme. O nome, as imagens e os descritores associados são removidos do IndexedDB. A exclusão também fica disponível se os modelos não carregarem. O botão **Limpar cadastro em andamento** descarta somente as fotos e o nome ainda não salvos. **Desligar câmera** libera o dispositivo; sair da página também encerra a captura.

## Como a comparação funciona

Cada imagem válida produz um descritor de 128 números. A distância euclidiana do rosto consultado é comparada com todas as amostras salvas. A menor distância por pessoa é usada como referência. O nome é exibido somente quando a melhor distância é no máximo **0,48** e existe uma margem de pelo menos **0,06** em relação à segunda pessoa mais próxima. Caso contrário, o resultado é desconhecido. Os parâmetros estão em `app/matcher.mjs`.

Esses valores são heurísticos: não representam porcentagem de certeza nem uma calibração para uma população específica. Teste com pessoas e imagens distintas no contexto de uso. Iluminação, posição, câmera, semelhança física e qualidade das imagens podem causar erros. Não há detecção de vivacidade: uma foto diante da câmera pode ser reconhecida. Este protótipo não deve ser usado como autenticação ou controle de acesso.

## Dados e persistência

Todo o processamento facial acontece no navegador. O servidor entrega arquivos estáticos; não recebe nem armazena fotos ou cadastros. São salvos somente nome, três imagens e seus descritores, além de um identificador técnico aleatório para permitir exclusão. Não há analytics, logs de reconhecimento ou serviços remotos de identificação.

Os dados não são criptografados pela aplicação. Qualquer pessoa com acesso ao mesmo perfil do navegador pode acessar os cadastros. Utilize apenas com a ciência das pessoas cadastradas. Limpar os dados do site remove todos os cadastros. Navegação privada pode não persistir os dados. Outro navegador, perfil, porta ou endereço tem um armazenamento separado (por exemplo, localhost e 127.0.0.1 são origens diferentes). Não há sincronização, backup ou autenticação de administrador.

## Estrutura

| Arquivo | Responsabilidade |
| --- | --- |
| `app/index.html` | Interface de reconhecimento, cadastro e exclusão |
| `app/style.css` | Layout responsivo |
| `app/app.mjs` | Câmera, leitura de fotos, detecção, cadastro e IndexedDB |
| `app/matcher.mjs` | Distância e seleção da correspondência |
| `scripts/setup.py` | Download da biblioteca e dos modelos |
| `server.py` | Servidor local de arquivos estáticos |
| `tests/matcher.test.mjs` | Testes das decisões de comparação |

## Verificação

```sh
node --test tests/matcher.test.mjs
python3 -m py_compile server.py scripts/setup.py
node --check app/app.mjs
```

Os testes automatizados cobrem correspondência, rosto desconhecido, base vazia, ambiguidade e múltiplas amostras. Não validam a precisão das redes neurais com pessoas reais.

Checklist manual após instalar os modelos: cadastrar com três imagens; recarregar e verificar persistência; reconhecer usando uma quarta imagem da pessoa; consultar uma pessoa não cadastrada; verificar o botão de novo cadastro; rejeitar imagem sem rosto ou com dois rostos; cancelar a permissão da câmera e usar upload; excluir um cadastro e confirmar que não é mais reconhecido. Os testes com câmera e inferência real precisam ser feitos em um navegador com os modelos baixados e as imagens apropriadas.


## Avaliar a regra de comparação

Separe três fotos por pessoa para cadastro e use outras fotos nas consultas. Inclua pessoas cadastradas e desconhecidas, com variações de iluminação e posição. Faça a coleta com autorização dos participantes e mantenha o conjunto fora da pasta do projeto.

Com o sistema aberto e os modelos carregados, é possível preparar o conjunto com fotos locais pelo console do navegador. Execute a função abaixo uma vez. Para cada foto, execute `await descritorDaFoto()` e selecione a imagem. A função usa o mesmo redimensionamento e a mesma análise da aplicação.

```js
const {descriptorFromImage} = await import('/app.mjs');
async function descritorDaFoto() {
  const input = document.createElement('input');
  input.type = 'file';
  input.accept = 'image/jpeg,image/png,image/webp';
  const file = await new Promise((resolve, reject) => {
    input.onchange = () => resolve(input.files[0]);
    input.oncancel = () => reject(new Error('Seleção cancelada.'));
    input.click();
  });
  const url = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    return await descriptorFromImage(image);
  } finally {
    URL.revokeObjectURL(url);
  }
}
```

O JSON contém duas listas.

- `people`: cada entrada tem um `id` fictício e `samples`, com três objetos `{ "descriptor": [...] }`.
- `queries`: cada entrada tem um `descriptor` de uma foto diferente e `expectedId` igual ao ID esperado ou `null` para uma pessoa desconhecida.

```sh
node scripts/evaluate.mjs /caminho/para/conjunto-local.json
```

O resultado compara a menor distância com a segunda menor distância por pessoa, usando o mesmo limite e a mesma margem para as duas regras. A tabela indica acertos, nomes errados, pessoas cadastradas rejeitadas e desconhecidos aceitos ou rejeitados. O reconhecimento da interface segue usando a regra da menor distância. Registre também quantas fotos foram rejeitadas durante a detecção antes de gerar o JSON, já que essas imagens não entram na comparação.
