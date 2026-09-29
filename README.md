# Controle Gestual V4.0 — Mãos e Cabeça

O aplicativo agora possui dois módulos selecionáveis na mesma interface:

- **Mãos**: mantém o controle, gestos, cliques e calibrações existentes.
- **Cabeça**: move o cursor pela orientação 3D do rosto (yaw e pitch), e não pela posição do rosto no quadro.

## Controle pela cabeça

Selecione **Cabeça** no campo **Módulo** e clique em **Calibrar cabeça**. O assistente captura centro, direita, esquerda, cima e baixo para definir o ponto neutro, medir sua amplitude confortável e corrigir automaticamente eixos invertidos pela câmera.

- girar o rosto à direita/esquerda move o cursor horizontalmente;
- inclinar o rosto para cima/baixo move o cursor verticalmente;
- voltar à zona neutra para o cursor;
- perder a detecção do rosto interrompe o movimento imediatamente.

A aba **Configurações > Controle pela cabeça** permite ajustar zona neutra, ângulos de velocidade máxima, velocidade, curva de resposta, suavização e inversão dos eixos. O preview desenha o contorno do rosto e uma seta com sua orientação.

O cursor é interpolado a 120 Hz, independentemente do FPS da câmera, preservando frações de pixel para manter movimentos lentos contínuos e acelerações suaves.

O pipeline continua leve: apenas o rastreador do módulo selecionado executa inferência em cada frame; o outro permanece inativo.

## Novidades da V3

### Diagnóstico em tempo real
A tela **Diagnóstico** mostra sem executar uma segunda inferência:

- gesto bruto e gesto estável;
- estado `IDLE / CANDIDATE / CONFIRMED / HOLDING / RELEASING`;
- progresso da confirmação;
- distância atual das pinças e seus limites;
- velocidade calculada da mão;
- zona morta dinâmica;
- limite de velocidade atual do cursor;
- métricas de formato da mão;
- distância e ângulo entre duas mãos;
- gesto composto detectado e ação disparada.

### Calibração automática dos gestos
O botão **Calibrar gestos** guia por seis amostras:

1. palma aberta;
2. punho fechado;
3. gesto V;
4. pinça indicador;
5. pinça médio;
6. duas mãos próximas.

O sistema calcula automaticamente limites individuais para:

- pinça indicador;
- pinça médio;
- punho/palma;
- abertura do V;
- distância de duas mãos.

### Máquina de estados temporal
Os gestos agora passam explicitamente por:

```text
IDLE -> CANDIDATE -> CONFIRMED -> HOLDING -> RELEASING
```

Isso reduz ações causadas por um único frame errado e mantém a diferença entre clique rápido e pinça mantida para arraste.

### Cursor adaptativo
O cursor usa a velocidade real da mão para mudar comportamento:

- movimento lento: velocidade menor e maior precisão;
- mão parada: zona morta aumenta automaticamente para eliminar tremor;
- movimento rápido: a zona morta diminui e o limite de velocidade sobe gradualmente.

Os parâmetros ficam em sliders no configurador.

### Perfis
Perfis padrão incluídos:

- **Equilibrado**;
- **Precisão**;
- **Rápido**;
- **Sofá**.

Também é possível salvar e excluir perfis personalizados. Perfis guardam tracking, cursor, ações e mapeamentos de gestos, mas não trocam sua câmera nem as opções visuais da interface.

### Gestos compostos
Além de posições estáticas, a V3 reconhece posição + movimento:

- punho + swipe esquerda/direita;
- palma + swipe esquerda/direita;
- palma aproximando da câmera;
- palma afastando da câmera;
- duas mãos girando horário/anti-horário.

Todos começam com **Nenhuma ação** para evitar surpresas e podem ser configurados livremente na aba **Gestos compostos**.

### Duas mãos
Continuam disponíveis:

- duas palmas;
- dois punhos;
- duas pinças;
- mãos próximas;
- afastar/aproximar mãos;
- agora também rotação com duas mãos.

## Desempenho

A V3 não adiciona outro modelo de IA. O pipeline continua:

```text
CÂMERA
  -> MediaPipe Hands ou Face Mesh (1x por frame)
  -> landmarks
  -> filtros temporais
  -> métricas leves / máquina de estados
  -> mouse e gestos

Preview: thread/cadência visual independente
Scanner de câmeras: thread independente
```

O diagnóstico apenas lê valores que o runtime já calculou. Perfis e calibração automática só fazem trabalho extra quando usados.

No Windows, o tracking mantém prioridade acima do normal e não entra em redução de velocidade quando a janela perde o foco. O preview é pausado automaticamente em segundo plano e retomado quando a aplicação volta à frente.

## Instalação

1. Execute `instalar.bat`.
2. Execute `iniciar.bat`.
3. Faça **Calibrar movimento**.
4. Faça **Calibrar gestos**.
5. Ative o controle.

## Configuração recomendada inicial

Comece com o perfil **Equilibrado**. Se o clique estiver falhando, execute a calibração automática antes de alterar manualmente o slider da pinça.

Para máquinas mais fracas, use preview entre **8 e 12 FPS** ou oculte o vídeo. Isso não limita o FPS do tracking.

## Warning do MediaPipe

A mensagem sobre `inference_feedback_manager` / `feedback tensors` continua não sendo necessária para o funcionamento. A V3 implementa estabilização temporal na própria aplicação.
