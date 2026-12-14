# Modo somente Klipper (sem BMCU)

[English](../Ender3_V3_SE_Klipper_Only.md) | **Português brasileiro**

O modo somente Klipper usa diretamente a extrusora original da Ender 3 V3 SE.
Não precisa de BMCU, do pacote BMCU-Klipper, do servo do cortador, do switch de
entrada nem da calha de purga. A tela original fica limpa: não mostra rótulo
nem menu de BMCU, e **Filamento** oferece apenas **Carregar filamento** e
**Retirar filamento**, com aquecimento. Cada impressão começa com a linha de
purga original da Ender no canto frontal esquerdo da mesa e, quando a escova
frontal opcional está configurada, limpa o bico antes da primeira camada.

<a id="what-changes"></a>
## O que muda

| Área | Somente Klipper | Com BMCU |
| --- | --- | --- |
| Painel e rodapé da tela | Nenhum texto de BMCU | Estado do canal e da rota |
| Menu **Filamento** | Carregar filamento / Retirar filamento | Quatro canais, retirada, purga e reset protegido |
| `ENDER_START_PRINT` | Aquece no canto frontal esquerdo, faz a linha de purga e usa a escova opcional | Exige um canal carregado e aquece sobre a calha |
| Purga e limpeza na calha e cortador | Não usados | Opcionais, calibrados em cada instalação |
| Alvo do bico acima de 150 °C com a impressora parada | Aplicado na hora | Estaciona antes sobre a calha quando XYZ estão referenciados |
| Calibrações da mesa pela tela | Mesa pré-aquecida a 60 °C antes | Mesa pré-aquecida a 60 °C antes |

O [cartão nativo do Mainsail](Ender3_V3_SE_Mainsail.md), opcional, se oculta
quando a integração BMCU não está carregada; assim o painel web também fica limpo.

<a id="new-installation"></a>
## Instalação nova

1. Grave o firmware e instale o host conforme o
   [guia de hardware e gravação](Ender3_V3_SE.md).
2. Copie o modelo, seus módulos e os arquivos de impressão monocor e da escova
   frontal para o diretório de configuração do Mainsail. Não substitua um
   `printer.cfg` calibrado:

   ```sh
   cp config/printer-creality-ender3-v3-se-gd32f303-2023.cfg \
     ~/printer_data/config/printer.cfg
   cp -r config/ender3-v3-se ~/printer_data/config/
   cp config/ender3-v3-se-validada/impressao.cfg \
     config/ender3-v3-se-validada/bmcu-escova-bico.cfg ~/printer_data/config/
   ```

3. No `printer.cfg`, descomente `[include impressao.cfg]` e, para a escova
   frontal opcional, `[include bmcu-escova-bico.cfg]`. Mantenha
   `[include ender3-v3-se/bmcu.cfg]` comentado. O arquivo da escova mantém o
   nome histórico, mas funciona sem BMCU.
4. Se quiser, deixe o modo explícito. Assim o Klipper se recusa a iniciar se
   ainda houver uma seção `[bmcu]` ou `[bmcu_ender_integration]` carregada, em
   vez de mostrar uma tela misturada:

   ```ini
   [e3v3se_display]
   filament_mode: klipper
   ```

5. Calibre o Z offset do CR-Touch e salve uma malha `default` antes da primeira
   impressão; o `ENDER_START_PRINT` carrega esse perfil.

<a id="switching-an-existing-bmcu-installation"></a>
## Trocar uma instalação existente com BMCU

1. Conclua ou cancele a impressão. Retire o canal ativo com
   `UNLOAD_ACTIVE_CHANNEL`, recolha o batente do cortador e leve o rolo
   direto até a extrusora. Guarde um backup privado da configuração.
2. No `printer.cfg`, comente o include do BMCU-Klipper que define `[bmcu]`, o
   include do switch de entrada (por exemplo `bmcu-switch.cfg`) e os includes
   da integração: `[include bmcu-multicor-ender.cfg]`,
   `[include bmcu-controles.cfg]`, `[include bmcu-formacao-ponta.cfg]`,
   `[include bmcu-cortador.cfg]` e `[include bmcu-cortador-servo.cfg]`.
3. Mantenha `[include ender3-v3-se/macros.cfg]`, `[include impressao.cfg]` e,
   se usar, `[include bmcu-escova-bico.cfg]`. Instale o host v2.5.0
   correspondente para que o arquivo da escova consiga carregar
   `[e3v3se_front_brush]`.
4. Defina `filament_mode: klipper` como mostrado acima e reinicie o Klipper com
   a impressora parada.
5. Para voltar à BMCU, restaure os includes comentados, troque `filament_mode`
   de volta para `auto` ou `bmcu`, reinicie e confirme pela tela o estado dos
   canais antes de carregar.

O pacote BMCU-Klipper pode continuar instalado para uma volta futura. O
Klipper não o carrega enquanto a seção `[bmcu]` estiver ausente.

<a id="filament-on-the-screen"></a>
## Filamento na tela

**Carregar filamento** aquece até o alvo atual do bico quando ele já permite
extrusão; caso contrário, usa o último material de pré-aquecimento escolhido
na tela (PLA a 200 °C por padrão). Em seguida empurra 10 mm para a engrenagem
pegar o filamento, 50 mm até o bico e 30 mm de purga, em passos curtos e
verificados. **Retirar filamento** aquece do mesmo modo, empurra 5 mm, recua
15 mm rapidamente para formar a ponta e puxa até a retração líquida chegar a
100 mm. Clique durante a operação para cancelá-la. O Mainsail executa as mesmas
sequências com `LOAD_FILAMENT` e `UNLOAD_FILAMENT`.

Esses padrões servem ao caminho direct drive original. Acompanhe a primeira
carga e a primeira retirada; ajuste `variable_capture_mm`, `variable_melt_mm`,
`variable_purge_mm` e `variable_unload_mm` em `_ENDER_FILAMENT_SETTINGS`
(`config/ender3-v3-se/macros.cfg`) se o seu caminho for diferente. Defina
`variable_calibrated: 0` para bloquear o movimento do filamento enquanto revisa.

<a id="print-start-prime-line-and-front-brush"></a>
## Início da impressão, linha de purga e escova frontal

O `ENDER_START_PRINT` aquece a mesa, mantém o bico em no máximo 150 °C enquanto
a mesa esquenta, faz o homing, carrega a malha `default`, vai para X5 Y20 e
espera ali a temperatura de impressão. Depois traça duas linhas de purga de
cerca de 170 mm ao longo de Y, de Y20 a Y190 em X5 e de volta em X5.6,
extrudando 15 mm de filamento em cada uma. Sobe para Z1 e, se habilitado, chama
`_ENDER_FRONT_BRUSH MODE=START` antes da primeira camada. O `ENDER_END_PRINT`
desliga os aquecedores e apresenta a peça; só chama `BMCU_STOP` quando esse
comando existe.

Calibre e habilite a escova com o mesmo
[procedimento da escova frontal](Ender3_V3_SE_Configuracao_Validada.md#optional-front-silicone-brush)
usado com BMCU. Sem a integração BMCU, `[e3v3se_front_brush]` fornece
`_ENDER_FRONT_BRUSH`, `BRUSH_TEST` e `CLEAN_NOZZLE`, com as mesmas verificações
de geometria. Uma limpeza automática que falhar desliga os aquecedores.

<a id="orcaslicer"></a>
## OrcaSlicer

Use os [trechos de início e fim do modo somente Klipper](../../profiles/orca/ender3-v3-se-klipper/README.pt-BR.md).
Não acrescente outra linha de purga depois do `ENDER_START_PRINT`.

<a id="calibration-and-heating"></a>
## Calibração e aquecimento

**Calibrar → Offset Z CR-Touch**, **Malha da mesa** e **Ajustar parafusos** aquecem
antes a mesa a 60 °C, ou mantêm um alvo mais alto já definido, e então fazem o
homing e começam. A tela mostra o aquecimento; um clique cancela antes do homing. Altere `calibration_bed_temp` em `[e3v3se_display]`, ou use
`0` para desativar esse pré-aquecimento.

Alvos manuais do bico, inclusive acima de 150 °C, são aplicados sem `G28` nos
dois modos. Com BMCU e eixos referenciados, o cabeçote ainda vai para cima da
calha antes de aquecer, para que o bico não escorra filamento na mesa.
