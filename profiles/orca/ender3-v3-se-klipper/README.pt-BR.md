# OrcaSlicer — Ender 3 V3 SE no modo somente Klipper

[English](README.md) | **Português brasileiro**

<a id="setup"></a>
## Configuração

Use estes trechos com o [modo somente Klipper](../../../docs/pt-BR/Ender3_V3_SE_Klipper_Only.md),
depois de incluir `impressao.cfg` no `printer.cfg`. Parta do perfil de
impressora Ender 3 V3 SE do Orca e salve um perfil de impressora do usuário com:

| Ajuste da impressora | Valor |
| --- | --- |
| G-code inicial | Conteúdo de `start.gcode` |
| G-code final | Conteúdo de `end.gcode` |
| Pausa | `PAUSE` |
| Firmware | Klipper |
| Extrusoras físicas | Uma, sem multimaterial de extrusora única |

O `ENDER_START_PRINT` aquece, faz o homing, carrega a malha `default`, traça a
linha de purga e executa a escova frontal opcional. Não acrescente outro homing,
sequência de temperatura ou linha de purga depois dele. O `ENDER_END_PRINT`
desliga os aquecedores e apresenta a peça.

Para impressão multicor com BMCU, use o [perfil BMCU](../ender3-v3-se-bmcu/README.pt-BR.md).
