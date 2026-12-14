# Pracinha — porte do rosto para a esteira

A pasta `personagem/` original (com `PracinhaFace.tsx`, `patience.ts`,
`PracinhaCobra.tsx`) não veio no clone de `pracinha-lab`. O rosto foi
portado para **canvas 2D vanilla** em `pracinha-face.js`, sem React.

## O que o porte mantém

- dois olhos de linha de frequência, com olhar que segue o cursor;
- boca-espectro que respira, fala e trabalha;
- pisca em intervalo irregular;
- spinner de pensar/trabalhar;
- paleta verde → âmbar → vermelho por paciência (`hsl(120 * patience)`);
- estados `idle`, `speaking`, `listening`, `thinking`, `working`,
  `happy`, `error`.

## Como a esteira usa

```js
const face = new PracinhaFace(document.querySelector("#pracinhaFace"));
face.setState("thinking");   // classificando fonte / rodando bateria
face.setState("working");    // processando cada ato
face.setPatience(0.2);       // documento MINADO
face.setPatience(0.9);       // documento LIMPO
face.setState("happy");      // fim do lote
face.setState("error");      // falha de ingestão/API
```

O canvas fica fixo no canto inferior direito de `ui/esteira.html` e é
servido por `/personagem/pracinha-face.js`.
