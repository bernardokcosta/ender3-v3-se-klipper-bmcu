import configparser
import re
import unittest

from jinja2 import Environment

from test_integracao import Gcmd, ROOT, installer
from test_manual_controls import ManualBench

COMANDO = 'BMCU_ENDER_MOVE_TO_PURGE'


class AquecimentoTests(unittest.TestCase):
    def test_inicio_aguarda_temperatura_final_sobre_a_purga(self):
        pasta = ROOT / 'config/ender3-v3-se-validada'
        casos = (
            ('impressao.cfg', 'ENDER_START_PRINT'),
            ('bmcu-multicor-ender.cfg', 'ENDER_START_MULTICOLOR'),
        )
        ambiente = Environment(
            block_start_string='{%',
            block_end_string='%}',
            variable_start_string='{',
            variable_end_string='}',
        )
        for arquivo, macro in casos:
            with self.subTest(macro=macro):
                parser = configparser.RawConfigParser()
                parser.read(pasta / arquivo)
                texto = ambiente.from_string(
                    parser['gcode_macro ' + macro]['gcode']
                ).render(
                    params={
                        'BED_TEMP': 80,
                        'NOZZLE_TEMP': 230,
                        'TOOL': 3,
                    },
                    printer={'bmcu': {'loaded_tools': {'bmcu0:2': 3}}},
                )
                bancada = ManualBench(loaded=2)
                bancada.extruder.max_e_dist = 50
                bancada.temperature = 150
                bancada.obj.purge_x = -5
                bancada.obj.purge_y = 125
                posicionou = aqueceu = False
                for linha in texto.splitlines():
                    linha = linha.strip()
                    if linha == COMANDO:
                        bancada.obj.posicionar_para_aquecimento(Gcmd())
                        posicionou = True
                    elif linha.startswith('M109 S230'):
                        self.assertTrue(posicionou)
                        self.assertEqual([-5, 125], bancada.position[:2])
                        self.assertGreater(bancada.head_waits, 0)
                        self.assertEqual(0, bancada.e)
                        bancada.temperature = 230
                        aqueceu = True
                    elif linha.startswith('M104 S'):
                        self.assertLessEqual(float(linha.split('S')[1]), 150)
                    else:
                        bancada.execute(linha)
                self.assertTrue(aqueceu)
                if macro == 'ENDER_START_PRINT':
                    self.assertEqual([5.6, 20], bancada.position[:2])

    def render_single_color(self, macro, printer):
        parser = configparser.RawConfigParser()
        parser.read(ROOT / 'config/ender3-v3-se-validada/impressao.cfg')
        ambiente = Environment(
            block_start_string='{%', block_end_string='%}',
            variable_start_string='{', variable_end_string='}',
        )

        def fail(text):
            raise RuntimeError(text)

        texto = ambiente.from_string(
            parser['gcode_macro ' + macro]['gcode']
        ).render(params={'BED_TEMP': 60, 'NOZZLE_TEMP': 210},
                 printer=printer, action_raise_error=fail)
        return [linha.strip() for linha in texto.splitlines()
                if linha.strip()]

    def test_klipper_only_start_draws_prime_line_then_brushes(self):
        linhas = self.render_single_color('ENDER_START_PRINT', {
            'gcode': {'commands': {'_ENDER_FRONT_BRUSH': {}}},
        })
        self.assertFalse([linha for linha in linhas if 'BMCU' in linha])
        self.assertEqual('_ENDER_FRONT_BRUSH MODE=ARM', linhas[0])
        self.assertEqual('_ENDER_FRONT_BRUSH MODE=START', linhas[-1])
        home = linhas.index('G28')
        corner = linhas.index('G1 X5 Y20 F6000')
        heat = linhas.index('M109 S210.0')
        prime = linhas.index('G1 Y190 E15 F1200')
        self.assertLess(home, corner)
        self.assertLess(corner, heat)
        self.assertLess(heat, prime)
        self.assertIn('M104 S150', linhas)
        sem_escova = self.render_single_color('ENDER_START_PRINT', {
            'gcode': {'commands': {}},
        })
        self.assertFalse([l for l in sem_escova if 'FRONT_BRUSH' in l])

    def test_klipper_only_end_does_not_call_bmcu(self):
        toolhead = {'homed_axes': 'xyz', 'axis_maximum': {'z': 250},
                    'position': {'z': 5}}
        linhas = self.render_single_color('ENDER_END_PRINT', {
            'gcode': {'commands': {}}, 'toolhead': toolhead,
        })
        self.assertNotIn('BMCU_STOP', linhas)
        self.assertIn('TURN_OFF_HEATERS', linhas)
        linhas = self.render_single_color('ENDER_END_PRINT', {
            'gcode': {'commands': {'BMCU_STOP': {}}}, 'toolhead': toolhead,
        })
        self.assertIn('BMCU_STOP', linhas)

    def test_installer_keeps_the_dual_mode_single_color_start(self):
        atual = (
            ROOT / 'config/ender3-v3-se-validada/impressao.cfg'
        ).read_text()
        self.assertEqual(atual, installer.corrigir_aquecimento_inicio(
            atual, 'ENDER_START_PRINT', monocor=True
        ))

    def test_posicionamento_frio_nao_libera_extrusao_nem_muda_alvo(self):
        bancada = ManualBench()
        bancada.obj.posicionar_para_aquecimento(Gcmd())
        self.assertEqual([-6, 123], bancada.position[:2])
        self.assertEqual(0, bancada.e)
        self.assertEqual(0, bancada.target)
        with self.assertRaisesRegex(RuntimeError, 'Heat the nozzle'):
            bancada.obj.position_head()

    def test_operacao_ativa_ou_sem_homing_nao_posiciona(self):
        for motivo in ('ocupada', 'sem_homing'):
            bancada = ManualBench()
            if motivo == 'ocupada':
                bancada.bmcu.active_operations = {'bmcu0': {}}
            else:
                bancada.homed_axes = ''
            with self.assertRaises(RuntimeError):
                bancada.obj.posicionar_para_aquecimento(Gcmd())
            self.assertEqual([], bancada.commands)

    def test_migracao_multicor_preserva_ajustes_e_outros_macros(self):
        antigo = installer.CONFIGURATION.replace('  ' + COMANDO + '\n', '')
        antigo = re.sub(r'(?m)^purge_mm: .+$', 'purge_mm: 29', antigo)
        extra = '\n[gcode_macro PERSONALIZADO]\ngcode:\n  M117 Teste\n'
        atualizado = installer.corrigir_aquecimento_inicio(
            antigo + extra, 'ENDER_START_MULTICOLOR'
        )
        self.assertIn('purge_mm: 29', atualizado)
        self.assertTrue(atualizado.endswith(extra))
        self.assertIn('  ' + COMANDO + '\n  M109 S{nozzle_temp}', atualizado)
        self.assertEqual(
            atualizado,
            installer.corrigir_aquecimento_inicio(
                atualizado, 'ENDER_START_MULTICOLOR'
            ),
        )

    def test_migracao_monocor_preserva_linha_de_preparacao(self):
        atual = (
            ROOT / 'test/bmcu_integracao/fixtures/impressao_bmcu_v2.cfg'
        ).read_text()
        antigo = atual.replace('  ' + COMANDO + '\n', '').replace(
            '  M109 S{nozzle_temp}\n  G1 X5 Y20 F6000\n',
            '  G1 X5 Y20 F6000\n  M109 S{nozzle_temp}\n',
        )
        atualizado = installer.corrigir_aquecimento_inicio(
            antigo, 'ENDER_START_PRINT', monocor=True
        )
        self.assertEqual(atual, atualizado)
        self.assertEqual(
            atualizado,
            installer.corrigir_aquecimento_inicio(
                atualizado, 'ENDER_START_PRINT', monocor=True
            ),
        )

    def test_migracao_do_macro_legado_com_bico_preserva_todo_o_resto(self):
        antigo = (
            ROOT / 'test/bmcu_integracao/fixtures/inicio_multicor_legado.cfg'
        ).read_text()
        atualizado = installer.corrigir_aquecimento_inicio(
            antigo, 'ENDER_INICIAR_MULTICOR'
        )
        esperado = antigo.replace(
            '  M109 S{bico}\n', '  ' + COMANDO + '\n  M109 S{bico}\n'
        )
        self.assertEqual(esperado, atualizado)
        self.assertEqual(
            atualizado, installer.corrigir_aquecimento_inicio(
                atualizado, 'ENDER_INICIAR_MULTICOR'
            )
        )
        parser = configparser.RawConfigParser()
        parser.read_string(atualizado)
        ambiente = Environment(
            block_start_string='{%', block_end_string='%}',
            variable_start_string='{', variable_end_string='}',
        )
        resultado = ambiente.from_string(
            parser['gcode_macro ENDER_INICIAR_MULTICOR']['gcode']
        ).render(params={
            'TEMP_MESA': 80, 'TEMP_BICO': 230, 'FERRAMENTA': 2
        })
        self.assertIn('M140 S80.0', resultado)
        self.assertIn('M104 S150.0', resultado)
        self.assertIn(COMANDO + '\nM109 S230.0', resultado)
        self.assertIn('BMCU_TROCAR_ENDER TOOL=2 ', resultado)

    def test_migracao_monocor_com_bico_preserva_variavel_e_preparacao(self):
        atual = (
            ROOT / 'test/bmcu_integracao/fixtures/impressao_bmcu_v2.cfg'
        ).read_text().replace('nozzle_temp', 'bico')
        antigo = atual.replace('  ' + COMANDO + '\n', '').replace(
            '  M109 S{bico}\n  G1 X5 Y20 F6000\n',
            '  G1 X5 Y20 F6000\n  M109 S{bico}\n',
        )
        self.assertEqual(
            atual, installer.corrigir_aquecimento_inicio(
                antigo, 'ENDER_START_PRINT', monocor=True
            )
        )

    def test_inicio_desconhecido_exige_revisao_sem_alterar_texto(self):
        for linha in ('M109 S{outra_temperatura}', 'G1 X8 Y22 F6000'):
            antigo = (
                '[gcode_macro ENDER_INICIAR_IMPRESSAO]\ngcode:\n'
                '  G1 X5 Y20 F6000\n  M109 S{nozzle_temp}\n'
            )
            if linha.startswith('M109'):
                antigo = antigo.replace('M109 S{nozzle_temp}', linha)
            else:
                antigo = antigo.replace('G1 X5 Y20 F6000', linha)
            with self.assertRaisesRegex(RuntimeError, 'Manually review'):
                installer.corrigir_aquecimento_inicio(
                    antigo, 'ENDER_INICIAR_IMPRESSAO', monocor=True
                )


if __name__ == '__main__':
    unittest.main()
