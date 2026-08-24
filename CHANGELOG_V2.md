# Alterações da V2

## Removido

- Rastreamento de rosto
- Rastreamento de olhos
- Controle por cabeça
- Modo slides
- Ditado
- Alternância F1–F6
- Uso simultâneo de duas câmeras

## Novo núcleo

- Um único modo: controle por mãos
- Uma câmera ativa por vez
- Hot-plug/hot-unplug com reenumeração de câmeras em execução
- Rastreamento de até duas mãos
- One Euro Filter independente para cada mão
- Confirmação temporal de gestos
- Confirmação temporal de soltura
- Grace period para perda momentânea da mão
- Calibração visual em centro/esquerda/direita/acima/abaixo
- Preview opcional
- Configuração gráfica de velocidades e tempos
- Mapeamento gráfico gesto → ação para 1 e 2 mãos

## Defaults preservados da ideia anterior

- Pinça indicador: clique esquerdo; manter vira arraste
- Pinça médio: clique direito
- Spock: rolagem vertical
- V: zoom vertical
- Polegar + mínimo: ativa/pausa
- Afastar/aproximar duas mãos: zoom

## V2.1 — interface e calibração

- Indicador em tempo real da mão na tela de calibração.
- Rastro curto da trajetória detectada.
- Linha visual entre a posição atual da mão e o alvo da calibração.
- Configurações integradas à janela principal; removido popup de configurações.
- Entradas numéricas substituídas por sliders contínuos.
- Valor atual mostrado ao lado de cada slider.
- Explicação individual de cada parâmetro.
- Indicação do efeito de aumentar (+) e diminuir (-) cada valor.
- Parâmetros bimanual adicionados à interface gráfica.

## V2.2 — desempenho e clique

- Scanner de câmeras movido para thread independente do tracking.
- `Atualizar câmeras` agora agenda o scan sem bloquear o MediaPipe.
- Apenas uma câmera continua ativa para captura.
- Preview desacoplado do FPS de tracking; padrão visual de 12 FPS.
- Landmarks são desenhados somente nos frames realmente destinados ao preview.
- Preview reaproveita a resolução de tracking em vez do frame maior da câmera.
- Removidas cópias de imagem da consulta comum `runtime.state()`.
- Calibração consulta somente estado numérico, sem copiar frame de vídeo.
- Redimensionamento visual alterado de LANCZOS para BILINEAR.
- Interface passa a identificar a métrica como `FPS tracking`.
- Novo slider para FPS do preview.
- Novos sliders para sensibilidade das pinças do indicador e do dedo médio.
- Limiares de pinça deixaram de ser constantes fixas no código.
