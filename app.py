from __future__ import annotations

import copy
import statistics
import time
import tkinter as tk
from tkinter import messagebox, ttk

import cv2
from PIL import Image, ImageTk

from calibration import HandCalibration
from config_manager import ConfigManager
from gesture_calibration import calculate_gesture_calibration
from gesture_engine import (
    ACTION_LABELS,
    COMPOUND_GESTURE_LABELS,
    ONE_HAND_GESTURE_LABELS,
    TWO_HAND_GESTURE_LABELS,
)
from head_calibration import calculate_head_calibration
from performance_policy import is_foreground_window
from profiles import BUILTIN_PROFILES, ProfileStore
from runtime import GestureRuntime


SLIDER_SPECS = [
    {"section":"cursor","key":"movement_range_percent","label":"Alcance físico usado","min":25.0,"max":100.0,"format":"{:.0f}%","description":"Quanto do movimento calibrado da mão é necessário para atravessar a tela.","minus":"menos = percorre mais tela com pouco movimento","plus":"mais = exige movimento maior e aumenta a precisão fina"},
    {"section":"cursor","key":"max_speed_px_per_second","label":"Velocidade máxima do cursor","min":800.0,"max":9000.0,"format":"{:.0f} px/s","description":"Teto de velocidade quando a mão se move rápido.","minus":"menos = cursor mais controlado","plus":"mais = atravessa a tela mais rapidamente"},
    {"section":"cursor","key":"min_speed_px_per_second","label":"Velocidade mínima adaptativa","min":200.0,"max":2500.0,"format":"{:.0f} px/s","description":"Velocidade usada em movimentos lentos antes da aceleração adaptativa entrar.","minus":"menos = mais precisão em movimentos pequenos","plus":"mais = resposta mais rápida mesmo devagar"},
    {"section":"cursor","key":"deadzone_pixels","label":"Zona morta base","min":0.0,"max":14.0,"format":"{:.1f} px","description":"Ignora microvariações do cursor perto do destino.","minus":"menos = responde a movimentos mínimos","plus":"mais = cursor fica mais firme parado"},
    {"section":"cursor","key":"stationary_deadzone_multiplier","label":"Zona morta inteligente em repouso","min":1.0,"max":4.0,"format":"{:.2f}x","description":"Amplia automaticamente a zona morta quando a mão está quase parada.","minus":"menos = pouca diferença entre parado e movimento","plus":"mais = trava melhor microtremores em repouso"},
    {"section":"cursor","key":"hand_speed_for_max","label":"Velocidade da mão para aceleração máxima","min":0.35,"max":2.5,"format":"{:.2f}","description":"Define quão rápido a mão precisa mover para liberar a velocidade máxima do cursor.","minus":"menos = acelera cedo","plus":"mais = exige gesto mais rápido para acelerar"},
    {"section":"cursor","key":"acceleration_curve","label":"Curva de aceleração","min":0.35,"max":1.8,"format":"{:.2f}","description":"Controla como a velocidade do cursor cresce conforme a mão acelera.","minus":"menos = aceleração agressiva logo no início","plus":"mais = aceleração gradual e previsível"},
    {"section":"cursor","key":"one_euro_min_cutoff","label":"Estabilidade em repouso","min":0.15,"max":3.0,"format":"{:.2f}","description":"Suavização do One Euro Filter em movimentos lentos.","minus":"menos = mais estável, porém com mais atraso","plus":"mais = resposta direta, porém pode tremer"},
    {"section":"cursor","key":"one_euro_beta","label":"Resposta do filtro a movimentos rápidos","min":0.0,"max":2.5,"format":"{:.2f}","description":"Reduz a suavização quando a mão ganha velocidade.","minus":"menos = movimento mais amortecido","plus":"mais = acompanha movimentos rápidos com menos atraso"},
    {"section":"tracking","key":"index_pinch_threshold","label":"Sensibilidade da pinça do indicador","min":0.30,"max":0.75,"format":"{:.2f}","description":"Distância relativa máxima entre polegar e indicador para reconhecer a pinça.","minus":"menos = exige pinça mais fechada","plus":"mais = clique mais fácil de reconhecer"},
    {"section":"tracking","key":"middle_pinch_threshold","label":"Sensibilidade da pinça do dedo médio","min":0.30,"max":0.75,"format":"{:.2f}","description":"Distância relativa máxima entre polegar e dedo médio.","minus":"menos = gesto mais exigente","plus":"mais = gesto mais tolerante"},
    {"section":"tracking","key":"v_gap_threshold","label":"Abertura mínima do gesto V","min":0.30,"max":1.20,"format":"{:.2f}","description":"Separação mínima entre indicador e médio para considerar o gesto V.","minus":"menos = V reconhecido com dedos mais próximos","plus":"mais = exige V mais aberto"},
    {"section":"tracking","key":"gesture_confirmation_seconds","label":"Tempo para confirmar gesto","min":0.02,"max":0.45,"format":"{:.2f} s","description":"Tempo de estabilidade antes de um gesto virar ação.","minus":"menos = resposta rápida, mais risco de falso positivo","plus":"mais = maior segurança, resposta mais lenta"},
    {"section":"tracking","key":"gesture_release_seconds","label":"Tempo para confirmar soltura","min":0.02,"max":0.45,"format":"{:.2f} s","description":"Tempo necessário para confirmar que o gesto terminou.","minus":"menos = solta mais rápido","plus":"mais = tolera oscilações curtas"},
    {"section":"tracking","key":"gesture_hold_seconds","label":"Tempo para estado HOLDING","min":0.10,"max":1.0,"format":"{:.2f} s","description":"Após esse tempo um gesto confirmado passa a ser considerado mantido.","minus":"menos = HOLDING aparece rapidamente","plus":"mais = exige manter o gesto por mais tempo"},
    {"section":"tracking","key":"hand_loss_grace_seconds","label":"Tolerância à perda da mão","min":0.0,"max":0.65,"format":"{:.2f} s","description":"Mantém o estado durante falhas curtas de tracking.","minus":"menos = cancela rapidamente quando perde a mão","plus":"mais = suporta mais frames perdidos"},
    {"section":"actions","key":"drag_hold_seconds","label":"Tempo para iniciar arraste","min":0.08,"max":1.2,"format":"{:.2f} s","description":"Tempo segurando a pinça antes de transformar clique em arraste.","minus":"menos = drag começa mais cedo","plus":"mais = reduz drag acidental"},
    {"section":"actions","key":"click_cooldown_seconds","label":"Intervalo mínimo entre cliques","min":0.03,"max":0.6,"format":"{:.2f} s","description":"Proteção contra cliques duplicados.","minus":"menos = permite clicar mais rápido","plus":"mais = maior proteção contra duplo disparo"},
    {"section":"actions","key":"repeat_seconds","label":"Intervalo de ações contínuas","min":0.03,"max":0.30,"format":"{:.2f} s","description":"Intervalo entre repetições de rolagem e zoom.","minus":"menos = ação contínua mais rápida","plus":"mais = ação mais controlada"},
    {"section":"actions","key":"scroll_deadzone_ratio","label":"Zona neutra da rolagem","min":0.01,"max":0.20,"format":"{:.3f}","description":"Deslocamento mínimo antes da rolagem começar.","minus":"menos = mais sensível","plus":"mais = exige movimento mais claro"},
    {"section":"actions","key":"scroll_gain","label":"Velocidade da rolagem","min":5.0,"max":120.0,"format":"{:.0f}","description":"Intensidade da rolagem por movimento.","minus":"menos = rolagem curta e precisa","plus":"mais = rolagem rápida"},
    {"section":"actions","key":"zoom_deadzone_ratio","label":"Zona neutra do zoom","min":0.01,"max":0.20,"format":"{:.3f}","description":"Deslocamento mínimo antes do zoom começar.","minus":"menos = zoom sensível","plus":"mais = exige movimento mais claro"},
    {"section":"actions","key":"zoom_gain","label":"Velocidade do zoom","min":5.0,"max":100.0,"format":"{:.0f}","description":"Intensidade do zoom por movimento.","minus":"menos = zoom gradual","plus":"mais = zoom rápido"},
    {"section":"bimanual","key":"together_distance_ratio","label":"Distância para mãos juntas","min":0.60,"max":3.20,"format":"{:.2f}","description":"Distância relativa máxima para reconhecer duas mãos próximas.","minus":"menos = mãos precisam ficar muito próximas","plus":"mais = reconhece a uma distância maior"},
    {"section":"bimanual","key":"motion_velocity_ratio_per_second","label":"Velocidade mínima de afastar/aproximar","min":0.15,"max":2.50,"format":"{:.2f}","description":"Velocidade mínima para gestos de expansão e contração.","minus":"menos = reconhece movimentos lentos","plus":"mais = exige movimento deliberado"},
    {"section":"bimanual","key":"rotation_velocity_degrees_per_second","label":"Velocidade mínima de rotação com 2 mãos","min":30.0,"max":260.0,"format":"{:.0f}°/s","description":"Velocidade angular mínima para reconhecer rotação com duas mãos.","minus":"menos = rotação mais sensível","plus":"mais = exige giro mais rápido"},
    {"section":"compound","key":"swipe_velocity_ratio_per_second","label":"Velocidade mínima dos swipes compostos","min":0.30,"max":2.50,"format":"{:.2f}","description":"Velocidade horizontal mínima para punho/palma + movimento.","minus":"menos = swipe mais fácil, mais sensível a ruído","plus":"mais = exige movimento rápido e intencional"},
    {"section":"compound","key":"push_velocity_ratio_per_second","label":"Velocidade mínima de empurrar/puxar","min":0.15,"max":1.50,"format":"{:.2f}","description":"Mudança relativa de tamanho da palma para detectar aproximação/afastamento da câmera.","minus":"menos = mais sensível","plus":"mais = exige movimento de profundidade mais evidente"},
    {"section":"compound","key":"confirmation_seconds","label":"Confirmação de gesto composto","min":0.02,"max":0.18,"format":"{:.2f} s","description":"Tempo mínimo para confirmar swipe/push/pull.","minus":"menos = captura gestos muito rápidos","plus":"mais = reduz disparos acidentais"},
    {"section":"compound","key":"cooldown_seconds","label":"Intervalo entre gestos compostos","min":0.20,"max":1.50,"format":"{:.2f} s","description":"Evita repetir o mesmo movimento várias vezes numa única passada.","minus":"menos = permite sequências rápidas","plus":"mais = evita repetição acidental"},
    {"section":"ui","key":"preview_fps","label":"FPS do vídeo de preview","min":5.0,"max":24.0,"format":"{:.0f} FPS","description":"Só afeta o vídeo da interface; o tracking continua independente.","minus":"menos = interface mais leve","plus":"mais = preview mais fluido e maior uso de CPU"},
]

HEAD_SLIDER_SPECS = [
    {"section":"head","key":"yaw_deadzone_degrees","label":"Zona neutra horizontal","min":0.5,"max":10.0,"format":"{:.1f}°","description":"Quanto você pode girar o rosto para os lados sem mover o cursor.","minus":"menos = responde a giros menores","plus":"mais = cursor mais firme ao olhar para frente"},
    {"section":"head","key":"pitch_deadzone_degrees","label":"Zona neutra vertical","min":0.5,"max":10.0,"format":"{:.1f}°","description":"Quanto você pode inclinar o rosto para cima ou para baixo sem mover o cursor.","minus":"menos = responde a inclinações menores","plus":"mais = cursor mais firme na posição neutra"},
    {"section":"head","key":"yaw_full_speed_degrees","label":"Ângulo para velocidade horizontal máxima","min":8.0,"max":40.0,"format":"{:.1f}°","description":"Giro lateral necessário para atingir a velocidade máxima.","minus":"menos = acelera com pouco giro","plus":"mais = controle progressivo e preciso"},
    {"section":"head","key":"pitch_full_speed_degrees","label":"Ângulo para velocidade vertical máxima","min":8.0,"max":35.0,"format":"{:.1f}°","description":"Inclinação vertical necessária para atingir a velocidade máxima.","minus":"menos = acelera com pouca inclinação","plus":"mais = exige movimento maior"},
    {"section":"head","key":"max_speed_px_per_second","label":"Velocidade máxima pela cabeça","min":300.0,"max":4000.0,"format":"{:.0f} px/s","description":"Velocidade do cursor quando o rosto atinge o ângulo máximo configurado.","minus":"menos = deslocamento mais controlado","plus":"mais = atravessa a tela rapidamente"},
    {"section":"head","key":"response_curve","label":"Curva de resposta da cabeça","min":0.40,"max":3.0,"format":"{:.2f}","description":"Controla como a velocidade cresce depois da zona neutra.","minus":"menos = resposta forte logo no início","plus":"mais = aceleração gradual"},
    {"section":"head","key":"smoothing_min_cutoff","label":"Estabilidade da orientação","min":0.15,"max":3.0,"format":"{:.2f}","description":"Suaviza pequenas oscilações do ângulo medido.","minus":"menos = mais estável, com algum atraso","plus":"mais = resposta direta"},
    {"section":"head","key":"smoothing_beta","label":"Resposta do filtro da cabeça","min":0.0,"max":0.8,"format":"{:.2f}","description":"Faz o filtro acompanhar mais depressa movimentos deliberados.","minus":"menos = movimento amortecido","plus":"mais = acompanha giros rápidos"},
    {"section":"head","key":"velocity_smoothing_seconds","label":"Fluidez da aceleração","min":0.0,"max":0.25,"format":"{:.2f} s","description":"Interpola aceleração e desaceleração do cursor entre os frames da câmera.","minus":"menos = resposta mais imediata","plus":"mais = movimento mais macio e gradual"},
]


class ScrollableFrame(ttk.Frame):
    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)
        self.window_id = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")
        self.inner.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.window_id, width=e.width))
        self.canvas.bind("<Enter>", lambda _e: self.canvas.bind_all("<MouseWheel>", self._wheel))
        self.canvas.bind("<Leave>", lambda _e: self.canvas.unbind_all("<MouseWheel>"))

    def _wheel(self, event):
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")


class SettingsPanel(ttk.Frame):
    def __init__(self, master, config_manager: ConfigManager, runtime: GestureRuntime, on_back) -> None:
        super().__init__(master, padding=10)
        self.config_manager = config_manager
        self.runtime = runtime
        self.on_back = on_back
        self.profile_store = ProfileStore()
        self.data = config_manager.snapshot()
        self.slider_vars: dict[tuple[str, str], tuple[tk.DoubleVar, dict]] = {}
        self.slider_value_vars: dict[tuple[str, str], tk.StringVar] = {}
        self.mapping_vars: dict[tuple[str, str], tuple[tk.StringVar, dict[str, str]]] = {}
        self.dominant_var = tk.StringVar(value=str(self.data["cursor"]["dominant_hand"]))
        self.overlay_var = tk.BooleanVar(value=bool(self.data["ui"].get("diagnostic_overlay", False)))
        self.head_invert_horizontal_var = tk.BooleanVar(value=bool(self.data["head"].get("invert_horizontal", False)))
        self.head_invert_vertical_var = tk.BooleanVar(value=bool(self.data["head"].get("invert_vertical", False)))
        self.profile_var = tk.StringVar(value=str(self.data.get("profiles", {}).get("active", "Equilibrado")))
        self.profile_name_var = tk.StringVar()
        self.saved_var = tk.StringVar(value="")
        self._build()

    def _build(self):
        header = ttk.Frame(self)
        header.pack(fill="x", pady=(0, 8))
        ttk.Label(header, text="Configurações", font=("Segoe UI", 18, "bold")).pack(side="left")
        ttk.Button(header, text="Voltar ao controle", command=self.on_back).pack(side="right")

        profile = ttk.LabelFrame(self, text="Perfis", padding=8)
        profile.pack(fill="x", pady=(0, 8))
        self.profile_combo = ttk.Combobox(profile, textvariable=self.profile_var, state="readonly", width=18)
        self.profile_combo.pack(side="left")
        ttk.Button(profile, text="Aplicar", command=self.apply_profile).pack(side="left", padx=5)
        ttk.Separator(profile, orient="vertical").pack(side="left", fill="y", padx=8)
        ttk.Entry(profile, textvariable=self.profile_name_var, width=20).pack(side="left")
        ttk.Button(profile, text="Salvar atual", command=self.save_custom_profile).pack(side="left", padx=5)
        ttk.Button(profile, text="Excluir perfil", command=self.delete_profile).pack(side="left")
        ttk.Label(profile, text="Padrões: Equilibrado, Precisão, Rápido e Sofá.").pack(side="right")
        self._refresh_profiles()

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)
        self._build_general()
        self._build_head()
        self._build_mapping("Gestos - 1 mão", "gestures_one_hand", ONE_HAND_GESTURE_LABELS)
        self._build_mapping("Gestos - 2 mãos", "gestures_two_hands", TWO_HAND_GESTURE_LABELS)
        self._build_mapping("Gestos compostos", "gestures_compound", COMPOUND_GESTURE_LABELS)

        footer = ttk.Frame(self)
        footer.pack(fill="x", pady=(10, 0))
        ttk.Label(footer, textvariable=self.saved_var).pack(side="left")
        ttk.Button(footer, text="Recarregar valores", command=self.reload_from_disk).pack(side="right", padx=(8, 0))
        ttk.Button(footer, text="Salvar e aplicar", command=self.save).pack(side="right")

    def _refresh_profiles(self):
        self.profile_store.load()
        self.profile_combo["values"] = self.profile_store.names()

    def _build_general(self):
        scroll = ScrollableFrame(self.notebook)
        self.notebook.add(scroll, text="Movimento e tempos")
        body = scroll.inner
        body.columnconfigure(0, weight=1)
        for row, spec in enumerate(SLIDER_SPECS):
            card = ttk.LabelFrame(body, text=spec["label"], padding=(12, 9))
            card.grid(row=row, column=0, sticky="ew", padx=8, pady=5)
            card.columnconfigure(0, weight=1)
            value = float(self.data[spec["section"]][spec["key"]])
            var = tk.DoubleVar(value=value)
            valvar = tk.StringVar(value=spec["format"].format(value))
            self.slider_vars[(spec["section"], spec["key"])] = (var, spec)
            self.slider_value_vars[(spec["section"], spec["key"])] = valvar
            top = ttk.Frame(card); top.grid(row=0, column=0, sticky="ew"); top.columnconfigure(0, weight=1)
            ttk.Label(top, text=spec["description"], wraplength=730, justify="left").grid(row=0, column=0, sticky="w")
            ttk.Label(top, textvariable=valvar, font=("Segoe UI", 10, "bold"), width=12, anchor="e").grid(row=0, column=1, sticky="e")
            slider = ttk.Scale(card, from_=spec["min"], to=spec["max"], orient="horizontal", variable=var)
            slider.grid(row=1, column=0, sticky="ew", pady=(8, 3))
            slider.configure(command=lambda raw, v=valvar, s=spec: v.set(s["format"].format(float(raw))))
            guide = ttk.Frame(card); guide.grid(row=2, column=0, sticky="ew"); guide.columnconfigure(0, weight=1); guide.columnconfigure(1, weight=1)
            ttk.Label(guide, text=f"-  {spec['minus']}", wraplength=390).grid(row=0, column=0, sticky="w")
            ttk.Label(guide, text=f"+  {spec['plus']}", wraplength=390, justify="right").grid(row=0, column=1, sticky="e")

        row = len(SLIDER_SPECS)
        card = ttk.LabelFrame(body, text="Outras opções", padding=10)
        card.grid(row=row, column=0, sticky="ew", padx=8, pady=6)
        ttk.Label(card, text="Mão dominante quando duas mãos estiverem visíveis:").grid(row=0, column=0, sticky="w")
        ttk.Combobox(card, textvariable=self.dominant_var, values=["right","left"], state="readonly", width=12).grid(row=0, column=1, sticky="w", padx=8)
        ttk.Checkbutton(card, text="Mostrar métricas de diagnóstico sobre o preview", variable=self.overlay_var).grid(row=1, column=0, columnspan=2, sticky="w", pady=(8,0))

    def _build_mapping(self, title: str, section: str, labels: dict[str, str]):
        scroll = ScrollableFrame(self.notebook)
        self.notebook.add(scroll, text=title)
        body = scroll.inner
        body.columnconfigure(1, weight=1)
        action_labels = [ACTION_LABELS[a] for a in ACTION_LABELS]
        reverse = {label: aid for aid, label in ACTION_LABELS.items()}
        for row, (gesture, label) in enumerate(labels.items()):
            ttk.Label(body, text=label, font=("Segoe UI", 10, "bold")).grid(row=row, column=0, sticky="w", padx=12, pady=8)
            current_id = self.data.get(section, {}).get(gesture, "none")
            var = tk.StringVar(value=ACTION_LABELS.get(current_id, ACTION_LABELS["none"]))
            self.mapping_vars[(section, gesture)] = (var, reverse)
            ttk.Combobox(body, textvariable=var, values=action_labels, state="readonly").grid(row=row, column=1, sticky="ew", padx=12, pady=8)

    def _build_head(self):
        scroll = ScrollableFrame(self.notebook)
        self.notebook.add(scroll, text="Controle pela cabeça")
        body = scroll.inner
        body.columnconfigure(0, weight=1)
        neutral = self.data["head"]
        ttk.Label(
            body,
            text=f"Posição neutra atual: yaw {neutral.get('neutral_yaw_degrees', 0.0):+.1f}° | pitch {neutral.get('neutral_pitch_degrees', 0.0):+.1f}°. Use 'Calibrar cabeça' na tela principal para recalibrar movimento e eixos.",
            wraplength=780,
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(8, 4))
        for row, spec in enumerate(HEAD_SLIDER_SPECS, start=1):
            card = ttk.LabelFrame(body, text=spec["label"], padding=(12, 9))
            card.grid(row=row, column=0, sticky="ew", padx=8, pady=5); card.columnconfigure(0, weight=1)
            value = float(self.data[spec["section"]][spec["key"]])
            var = tk.DoubleVar(value=value); valvar = tk.StringVar(value=spec["format"].format(value))
            self.slider_vars[(spec["section"], spec["key"])] = (var, spec)
            self.slider_value_vars[(spec["section"], spec["key"])] = valvar
            top = ttk.Frame(card); top.grid(row=0, column=0, sticky="ew"); top.columnconfigure(0, weight=1)
            ttk.Label(top, text=spec["description"], wraplength=730).grid(row=0, column=0, sticky="w")
            ttk.Label(top, textvariable=valvar, font=("Segoe UI", 10, "bold"), width=12, anchor="e").grid(row=0, column=1, sticky="e")
            slider = ttk.Scale(card, from_=spec["min"], to=spec["max"], orient="horizontal", variable=var)
            slider.grid(row=1, column=0, sticky="ew", pady=(8, 3))
            slider.configure(command=lambda raw, v=valvar, s=spec: v.set(s["format"].format(float(raw))))
            guide = ttk.Frame(card); guide.grid(row=2, column=0, sticky="ew"); guide.columnconfigure(0, weight=1); guide.columnconfigure(1, weight=1)
            ttk.Label(guide, text=f"-  {spec['minus']}", wraplength=390).grid(row=0, column=0, sticky="w")
            ttk.Label(guide, text=f"+  {spec['plus']}", wraplength=390).grid(row=0, column=1, sticky="e")
        options = ttk.LabelFrame(body, text="Direção", padding=10)
        options.grid(row=len(HEAD_SLIDER_SPECS)+1, column=0, sticky="ew", padx=8, pady=6)
        ttk.Checkbutton(options, text="Inverter movimento horizontal", variable=self.head_invert_horizontal_var).pack(anchor="w")
        ttk.Checkbutton(options, text="Inverter movimento vertical", variable=self.head_invert_vertical_var).pack(anchor="w", pady=(6,0))

    def _collect_current(self) -> dict:
        updated = copy.deepcopy(self.data)
        for (section, key), (var, _spec) in self.slider_vars.items():
            updated[section][key] = float(var.get())
        updated["cursor"]["dominant_hand"] = self.dominant_var.get()
        updated["ui"]["diagnostic_overlay"] = bool(self.overlay_var.get())
        updated["head"]["invert_horizontal"] = bool(self.head_invert_horizontal_var.get())
        updated["head"]["invert_vertical"] = bool(self.head_invert_vertical_var.get())
        for (section, gesture), (var, reverse) in self.mapping_vars.items():
            updated.setdefault(section, {})[gesture] = reverse[var.get()]
        return updated

    def save(self):
        updated = self._collect_current()
        self.config_manager.replace(updated)
        self.data = self.config_manager.snapshot()
        self.runtime.command("reload_config")
        self.saved_var.set("Configurações salvas e aplicadas.")

    def reload_from_disk(self):
        self.data = self.config_manager.snapshot()
        for (section, key), (var, spec) in self.slider_vars.items():
            value = float(self.data[section][key])
            var.set(value); self.slider_value_vars[(section,key)].set(spec["format"].format(value))
        self.dominant_var.set(str(self.data["cursor"]["dominant_hand"]))
        self.overlay_var.set(bool(self.data["ui"].get("diagnostic_overlay", False)))
        self.head_invert_horizontal_var.set(bool(self.data["head"].get("invert_horizontal", False)))
        self.head_invert_vertical_var.set(bool(self.data["head"].get("invert_vertical", False)))
        self.profile_var.set(str(self.data.get("profiles", {}).get("active", "Equilibrado")))
        for (section, gesture), (var, _reverse) in self.mapping_vars.items():
            var.set(ACTION_LABELS.get(self.data.get(section, {}).get(gesture, "none"), ACTION_LABELS["none"]))
        self._refresh_profiles()
        self.saved_var.set("Valores recarregados.")

    def apply_profile(self):
        name = self.profile_var.get().strip()
        try:
            updated = self.profile_store.apply(name, self._collect_current())
        except KeyError:
            self.saved_var.set("Perfil não encontrado."); return
        self.config_manager.replace(updated)
        self.runtime.command("reload_config")
        self.reload_from_disk()
        self.saved_var.set(f"Perfil '{name}' aplicado.")

    def save_custom_profile(self):
        name = self.profile_name_var.get().strip()
        try:
            self.save()
            saved = self.profile_store.save_custom(name, self.config_manager.snapshot())
        except ValueError as exc:
            self.saved_var.set(str(exc)); return
        updated = self.profile_store.apply(saved, self.config_manager.snapshot())
        self.config_manager.replace(updated); self.runtime.command("reload_config")
        self._refresh_profiles(); self.profile_var.set(saved); self.profile_name_var.set("")
        self.saved_var.set(f"Perfil '{saved}' salvo e ativado.")

    def delete_profile(self):
        name = self.profile_var.get().strip()
        if name in BUILTIN_PROFILES:
            self.saved_var.set("Perfis padrão não podem ser excluídos."); return
        if self.profile_store.delete_custom(name):
            self._refresh_profiles(); self.profile_var.set("Equilibrado"); self.saved_var.set("Perfil excluído.")
        else:
            self.saved_var.set("Perfil personalizado não encontrado.")


class DiagnosticsPanel(ttk.Frame):
    def __init__(self, master, config_manager: ConfigManager, on_back) -> None:
        super().__init__(master, padding=12)
        self.config_manager = config_manager
        self._cfg = config_manager.snapshot()
        self._cfg_at = 0.0
        header = ttk.Frame(self); header.pack(fill="x", pady=(0,10))
        ttk.Label(header, text="Diagnóstico em tempo real", font=("Segoe UI",18,"bold")).pack(side="left")
        ttk.Button(header, text="Voltar ao controle", command=on_back).pack(side="right")
        ttk.Label(self, text="Esta tela só lê métricas já calculadas pelo tracking; não executa uma segunda inferência.").pack(anchor="w", pady=(0,10))

        states = ttk.LabelFrame(self, text="Máquina de estados", padding=10); states.pack(fill="x", pady=5)
        self.state_text = tk.StringVar(); ttk.Label(states, textvariable=self.state_text, font=("Consolas",10), justify="left").pack(anchor="w")

        pinches = ttk.LabelFrame(self, text="Pinças", padding=10); pinches.pack(fill="x", pady=5)
        self.index_text = tk.StringVar(); self.middle_text = tk.StringVar()
        ttk.Label(pinches, textvariable=self.index_text).grid(row=0,column=0,sticky="w")
        self.index_bar = ttk.Progressbar(pinches, maximum=150); self.index_bar.grid(row=0,column=1,sticky="ew",padx=10)
        ttk.Label(pinches, textvariable=self.middle_text).grid(row=1,column=0,sticky="w")
        self.middle_bar = ttk.Progressbar(pinches, maximum=150); self.middle_bar.grid(row=1,column=1,sticky="ew",padx=10)
        pinches.columnconfigure(1,weight=1)

        motion = ttk.LabelFrame(self, text="Movimento e cursor adaptativo", padding=10); motion.pack(fill="x", pady=5)
        self.motion_text = tk.StringVar(); ttk.Label(motion, textvariable=self.motion_text, font=("Consolas",10), justify="left").pack(anchor="w")
        shape = ttk.LabelFrame(self, text="Forma da mão e duas mãos", padding=10); shape.pack(fill="x", pady=5)
        self.shape_text = tk.StringVar(); ttk.Label(shape, textvariable=self.shape_text, font=("Consolas",10), justify="left").pack(anchor="w")

    @staticmethod
    def _fmt(v, digits=2):
        return "--" if v is None else f"{v:.{digits}f}"

    def update_state(self, state):
        now = time.monotonic()
        if now - self._cfg_at >= 1.0:
            self._cfg = self.config_manager.snapshot()
            self._cfg_at = now
        cfg = self._cfg
        if state.control_module == "head":
            self.state_text.set(
                f"módulo: CABEÇA | rosto: {'detectado' if state.face_detected else 'não detectado'}\n"
                f"yaw: {self._fmt(state.head_yaw_degrees,1)}° | pitch: {self._fmt(state.head_pitch_degrees,1)}° | roll: {self._fmt(state.head_roll_degrees,1)}°"
            )
            self.index_text.set(f"desvio horizontal: {state.head_yaw_offset:+.1f}°")
            self.middle_text.set(f"desvio vertical:   {state.head_pitch_offset:+.1f}°")
            yaw_full = max(1.0, float(cfg["head"]["yaw_full_speed_degrees"])); pitch_full = max(1.0, float(cfg["head"]["pitch_full_speed_degrees"]))
            self.index_bar["value"] = min(150, abs(state.head_yaw_offset) / yaw_full * 100)
            self.middle_bar["value"] = min(150, abs(state.head_pitch_offset) / pitch_full * 100)
            self.motion_text.set(
                f"velocidade horizontal: {state.head_velocity_x:+.0f} px/s\n"
                f"velocidade vertical:   {state.head_velocity_y:+.0f} px/s\n"
                f"zona neutra: {cfg['head']['yaw_deadzone_degrees']:.1f}° horizontal / {cfg['head']['pitch_deadzone_degrees']:.1f}° vertical"
            )
            self.shape_text.set(
                f"neutro calibrado: yaw {cfg['head']['neutral_yaw_degrees']:+.1f}° | pitch {cfg['head']['neutral_pitch_degrees']:+.1f}°\n"
                "O controle usa a orientação 3D; deslocar o rosto sem girá-lo não move o cursor."
            )
            return
        self.state_text.set(
            f"1 mão   bruto: {state.raw_one_hand_gesture:<18} candidato: {state.one_candidate:<18} estável: {state.one_hand_gesture:<18} fase: {state.one_phase:<10} {state.one_progress*100:5.1f}%\n"
            f"2 mãos  bruto: {state.raw_two_hand_gesture:<18} candidato: {state.two_candidate:<18} estável: {state.two_hand_gesture:<18} fase: {state.two_phase:<10} {state.two_progress*100:5.1f}%\n"
            f"composto bruto: {state.raw_compound_gesture:<18} candidato: {state.compound_candidate:<18} estável: {state.compound_gesture:<18} fase: {state.compound_phase:<10} {state.compound_progress*100:5.1f}%\n"
            f"ação atual: {state.active_action}"
        )
        idx_thr = float(cfg["tracking"]["index_pinch_threshold"]); mid_thr = float(cfg["tracking"]["middle_pinch_threshold"])
        idx = state.index_pinch_ratio; mid = state.middle_pinch_ratio
        idx_status = "PINÇA" if idx is not None and idx <= idx_thr else "aberta"
        mid_status = "PINÇA" if mid is not None and mid <= mid_thr else "aberta"
        self.index_text.set(f"Indicador  atual {self._fmt(idx)} | limite {idx_thr:.2f} | {idx_status}")
        self.middle_text.set(f"Médio      atual {self._fmt(mid)} | limite {mid_thr:.2f} | {mid_status}")
        self.index_bar["value"] = 150 if idx is None else min(150, idx*100)
        self.middle_bar["value"] = 150 if mid is None else min(150, mid*100)
        self.motion_text.set(
            f"velocidade da mão: {state.hand_speed:.3f} coord/s\n"
            f"zona morta dinâmica: {state.dynamic_deadzone:.2f} px\n"
            f"limite de velocidade atual: {state.cursor_speed_limit:.0f} px/s\n"
            f"distância até alvo do cursor: {state.cursor_target_distance:.1f} px"
        )
        self.shape_text.set(
            f"distância média pontas/pulso: {self._fmt(state.tip_distance_ratio)} | abertura: {self._fmt(state.openness_score)} | gap V: {self._fmt(state.v_gap_ratio)}\n"
            f"distância entre mãos: {self._fmt(state.two_hand_distance_ratio)} | ângulo entre mãos: {self._fmt(state.two_hand_angle_degrees,1)}°"
        )


class GestureCalibrationPanel(ttk.Frame):
    STAGES = [
        ("open", "Palma aberta", "Abra bem uma mão, dedos estendidos.", 1),
        ("fist", "Punho fechado", "Feche completamente a mesma mão.", 1),
        ("v", "Gesto V", "Mostre somente indicador e médio formando um V confortável.", 1),
        ("index", "Pinça indicador", "Encoste polegar e indicador como você naturalmente faria para clicar.", 1),
        ("middle", "Pinça médio", "Encoste polegar e dedo médio.", 1),
        ("together", "Duas mãos próximas", "Mostre as duas mãos na distância que deve contar como 'mãos juntas'.", 2),
    ]

    def __init__(self, master, runtime: GestureRuntime, config_manager: ConfigManager, on_back) -> None:
        super().__init__(master, padding=12)
        self.runtime = runtime; self.config_manager = config_manager; self.on_back = on_back
        self.stage_index = 0; self.capturing = False; self.capture_started = 0.0; self.capture_seconds = 1.5
        self.samples: dict[str,list[dict]] = {key:[] for key, *_ in self.STAGES}
        header=ttk.Frame(self); header.pack(fill="x")
        ttk.Label(header,text="Calibração automática dos gestos",font=("Segoe UI",18,"bold")).pack(side="left")
        ttk.Button(header,text="Voltar",command=self.cancel).pack(side="right")
        ttk.Label(self,text="O sistema mede sua própria mão e calcula limiares. Durante a captura, apenas mantenha o gesto pedido.").pack(anchor="w",pady=(8,14))
        self.title_var=tk.StringVar(); self.instruction_var=tk.StringVar(); self.live_var=tk.StringVar(); self.status_var=tk.StringVar(value="")
        ttk.Label(self,textvariable=self.title_var,font=("Segoe UI",20,"bold")).pack(pady=(20,5))
        ttk.Label(self,textvariable=self.instruction_var,font=("Segoe UI",12),wraplength=800,justify="center").pack(pady=5)
        self.progress=ttk.Progressbar(self,maximum=100,length=620); self.progress.pack(pady=18)
        ttk.Label(self,textvariable=self.live_var,font=("Consolas",10),justify="left").pack(pady=8)
        ttk.Label(self,textvariable=self.status_var).pack(pady=8)
        controls=ttk.Frame(self); controls.pack(pady=12)
        self.capture_btn=ttk.Button(controls,text="Capturar esta etapa",command=self.start_capture); self.capture_btn.pack(side="left",padx=5)
        ttk.Button(controls,text="Reiniciar calibração",command=self.reset).pack(side="left",padx=5)
        self._show_stage(); self.after(80,self._tick)

    def cancel(self):
        self.capturing=False; self.runtime.command("set_control",False); self.on_back()

    def reset(self):
        self.stage_index=0; self.capturing=False; self.samples={key:[] for key,*_ in self.STAGES}; self.progress["value"]=0; self.status_var.set(""); self._show_stage()

    def _show_stage(self):
        if self.stage_index >= len(self.STAGES): return
        _key,label,instruction,_hands=self.STAGES[self.stage_index]
        self.title_var.set(f"Etapa {self.stage_index+1}/{len(self.STAGES)} — {label}")
        self.instruction_var.set(instruction); self.capture_btn.configure(state="normal",text="Capturar esta etapa")

    def start_capture(self):
        if self.capturing: return
        self.runtime.command("set_control",False)
        self.capturing=True; self.capture_started=time.monotonic(); self.progress["value"]=0
        self.status_var.set("Capturando..."); self.capture_btn.configure(state="disabled")
        key=self.STAGES[self.stage_index][0]; self.samples[key]=[]

    def _sample(self,state) -> dict | None:
        key, _label, _instr, required_hands = self.STAGES[self.stage_index]
        if state.hand_count < required_hands: return None
        base={"tip":state.tip_distance_ratio,"idx":state.index_pinch_ratio,"mid":state.middle_pinch_ratio,"vgap":state.v_gap_ratio,"two":state.two_hand_distance_ratio}
        if key=="together" and base["two"] is None: return None
        if key!="together" and base["tip"] is None: return None
        return base

    def _tick(self):
        if not self.winfo_exists(): return
        state=self.runtime.state()
        self.live_var.set(
            f"mãos: {state.hand_count} | pinça indicador: {DiagnosticsPanel._fmt(state.index_pinch_ratio)} | pinça médio: {DiagnosticsPanel._fmt(state.middle_pinch_ratio)}\n"
            f"forma: {DiagnosticsPanel._fmt(state.tip_distance_ratio)} | gap V: {DiagnosticsPanel._fmt(state.v_gap_ratio)} | distância 2M: {DiagnosticsPanel._fmt(state.two_hand_distance_ratio)}"
        )
        if self.capturing:
            elapsed=time.monotonic()-self.capture_started; self.progress["value"]=min(100,elapsed/self.capture_seconds*100)
            sample=self._sample(state)
            if sample is not None: self.samples[self.STAGES[self.stage_index][0]].append(sample)
            if elapsed>=self.capture_seconds:
                key=self.STAGES[self.stage_index][0]
                self.capturing=False
                if len(self.samples[key])<5:
                    self.status_var.set("Poucas amostras válidas. Repita a etapa mantendo a(s) mão(s) visível(is).")
                    self.capture_btn.configure(state="normal")
                else:
                    self.stage_index+=1; self.progress["value"]=0
                    if self.stage_index>=len(self.STAGES): self._finish()
                    else:
                        self.status_var.set("Etapa capturada."); self._show_stage()
        self.after(80,self._tick)

    @staticmethod
    def _median(samples,key):
        vals=[s[key] for s in samples if s.get(key) is not None]
        return statistics.median(vals) if vals else None

    def _finish(self):
        try:
            cfg, summary = calculate_gesture_calibration(self.samples, self.config_manager.snapshot())
            self.config_manager.replace(cfg); self.runtime.command("reload_config")
            self.title_var.set("Calibração concluída")
            self.instruction_var.set("Os limites foram calculados e aplicados. Você pode refiná-los depois nos sliders.")
            self.status_var.set(
                f"Indicador {summary['index_pinch_threshold']:.2f} | Médio {summary['middle_pinch_threshold']:.2f} | "
                f"V {summary['v_gap_threshold']:.2f} | 2 mãos {summary['together_distance_ratio']:.2f}"
            )
            self.capture_btn.configure(state="disabled")
        except Exception as exc:
            self.status_var.set(f"Não foi possível calcular a calibração: {exc}. Reinicie e tente novamente.")
            self.capture_btn.configure(state="disabled")


class HeadCalibrationWindow(tk.Toplevel):
    STAGES = [
        ("center", "Centro", "Olhe naturalmente para a câmera, com o rosto reto."),
        ("right", "Direita", "Gire o rosto para a SUA direita, sem deslocar o corpo."),
        ("left", "Esquerda", "Gire o rosto para a SUA esquerda."),
        ("up", "Cima", "Incline o rosto para cima."),
        ("down", "Baixo", "Incline o rosto para baixo."),
    ]

    def __init__(self, master, runtime: GestureRuntime, config_manager: ConfigManager, on_done) -> None:
        super().__init__(master)
        self.runtime = runtime
        self.config_manager = config_manager
        self.on_done = on_done
        self.stage_index = 0
        self.samples: dict[str, list[tuple[float, float]]] = {key: [] for key, *_ in self.STAGES}
        self.capturing = False
        self.capture_started = 0.0
        self.capture_seconds = 1.2
        self.title("Calibração do movimento da cabeça")
        self.geometry("760x500")
        self.minsize(680, 440)
        self.transient(master)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.runtime.command("set_control", False)

        body = ttk.Frame(self, padding=20); body.pack(fill="both", expand=True)
        ttk.Label(body, text="Calibração da cabeça", font=("Segoe UI", 20, "bold")).pack(pady=(0, 8))
        ttk.Label(
            body,
            text="Vamos medir o centro e as quatro direções. Assim o sistema identifica automaticamente se algum eixo da câmera está invertido.",
            wraplength=680,
            justify="center",
        ).pack(pady=(0, 18))
        self.stage_var = tk.StringVar(); self.instruction_var = tk.StringVar(); self.live_var = tk.StringVar(); self.status_var = tk.StringVar()
        ttk.Label(body, textvariable=self.stage_var, font=("Segoe UI", 18, "bold")).pack(pady=5)
        ttk.Label(body, textvariable=self.instruction_var, font=("Segoe UI", 12), wraplength=650, justify="center").pack(pady=6)
        self.progress = ttk.Progressbar(body, maximum=100, length=560); self.progress.pack(pady=18)
        ttk.Label(body, textvariable=self.live_var, font=("Consolas", 11)).pack(pady=5)
        ttk.Label(body, textvariable=self.status_var, wraplength=650, justify="center").pack(pady=8)
        controls = ttk.Frame(body); controls.pack(side="bottom", pady=8)
        self.capture_button = ttk.Button(controls, text="Capturar esta posição", command=self.start_capture)
        self.capture_button.pack(side="left", padx=5)
        ttk.Button(controls, text="Cancelar", command=self.close).pack(side="left", padx=5)
        self._show_stage()
        self.after(50, self._tick)

    def _show_stage(self):
        if self.stage_index >= len(self.STAGES):
            return
        _key, label, instruction = self.STAGES[self.stage_index]
        self.stage_var.set(f"Etapa {self.stage_index + 1}/{len(self.STAGES)} — {label}")
        self.instruction_var.set(instruction)
        self.status_var.set("Assuma a posição e clique em capturar. Mantenha o rosto parado durante a barra.")
        self.capture_button.configure(state="normal", text="Capturar esta posição")

    def start_capture(self):
        if self.capturing:
            return
        state = self.runtime.state()
        if not state.face_detected or state.head_yaw_degrees is None or state.head_pitch_degrees is None:
            self.status_var.set("Rosto não detectado. Ajuste a câmera e tente novamente.")
            return
        key = self.STAGES[self.stage_index][0]
        self.samples[key] = []
        self.capturing = True
        self.capture_started = time.monotonic()
        self.progress["value"] = 0
        self.status_var.set("Capturando... mantenha a posição.")
        self.capture_button.configure(state="disabled")

    def _tick(self):
        if not self.winfo_exists():
            return
        state = self.runtime.state()
        self.live_var.set(
            f"rosto: {'detectado' if state.face_detected else 'não detectado'} | "
            f"horizontal: {DiagnosticsPanel._fmt(state.head_yaw_degrees, 1)}° | vertical: {DiagnosticsPanel._fmt(state.head_pitch_degrees, 1)}°"
        )
        if self.capturing:
            elapsed = time.monotonic() - self.capture_started
            self.progress["value"] = min(100, elapsed / self.capture_seconds * 100)
            if state.face_detected and state.head_yaw_degrees is not None and state.head_pitch_degrees is not None:
                key = self.STAGES[self.stage_index][0]
                self.samples[key].append((state.head_yaw_degrees, state.head_pitch_degrees))
            if elapsed >= self.capture_seconds:
                self._finish_stage()
        self.after(50, self._tick)

    def _finish_stage(self):
        self.capturing = False
        key = self.STAGES[self.stage_index][0]
        values = self.samples[key]
        if len(values) < 8:
            self.status_var.set("Poucas amostras válidas. Mantenha o rosto visível e repita esta etapa.")
            self.capture_button.configure(state="normal")
            return
        yaw_spread = statistics.pstdev(value[0] for value in values)
        pitch_spread = statistics.pstdev(value[1] for value in values)
        if max(yaw_spread, pitch_spread) > 2.5:
            self.status_var.set("Houve movimento demais durante a captura. Repita mantendo a posição estável.")
            self.capture_button.configure(state="normal")
            return
        self.stage_index += 1
        self.progress["value"] = 0
        if self.stage_index < len(self.STAGES):
            self._show_stage()
        else:
            self._finish_calibration()

    def _finish_calibration(self):
        try:
            updated, summary = calculate_head_calibration(self.samples, self.config_manager.snapshot())
        except ValueError as exc:
            self.stage_index = 0
            self.samples = {key: [] for key, *_ in self.STAGES}
            self._show_stage()
            self.status_var.set(f"Não foi possível calibrar: {exc}. A sequência foi reiniciada.")
            return
        self.config_manager.replace(updated)
        self.runtime.command("reload_config")
        horizontal = "invertido e corrigido" if summary["invert_horizontal"] else "normal"
        vertical = "invertido e corrigido" if summary["invert_vertical"] else "normal"
        self.stage_var.set("Calibração concluída")
        self.instruction_var.set(
            f"Eixo horizontal: {horizontal} | eixo vertical: {vertical}\n"
            f"Zona neutra: {summary['yaw_deadzone_degrees']:.1f}° / {summary['pitch_deadzone_degrees']:.1f}° | "
            f"alcance: {summary['yaw_full_speed_degrees']:.1f}° / {summary['pitch_full_speed_degrees']:.1f}°"
        )
        self.status_var.set("As configurações foram salvas e aplicadas.")
        self.capture_button.configure(text="Concluir", state="normal", command=self.close)
        self.on_done()

    def close(self):
        self.capturing = False
        self.destroy()


class CalibrationWindow(tk.Toplevel):
    TARGETS=[("center",0.50,0.50,"CENTRO"),("left",0.12,0.50,"ESQUERDA"),("right",0.88,0.50,"DIREITA"),("top",0.50,0.14,"ACIMA"),("bottom",0.50,0.86,"ABAIXO")]
    def __init__(self,master,runtime:GestureRuntime,on_done) -> None:
        super().__init__(master); self.runtime=runtime; self.on_done=on_done
        self.title("Calibração do movimento das mãos"); self.geometry("900x620"); self.configure(bg="#0b0d10")
        self.canvas=tk.Canvas(self,bg="#0b0d10",highlightthickness=0); self.canvas.pack(fill="both",expand=True)
        self.samples={k:[] for k,*_ in self.TARGETS}; self.index=0; self.target_started=time.monotonic(); self.last_centers=[]; self.hand_trail=[]
        self.after(50,self._tick)
    def _draw(self,progress,info,hand_center=None):
        self.canvas.delete("all"); w=max(1,self.canvas.winfo_width()); h=max(1,self.canvas.winfo_height()); _,nx,ny,label=self.TARGETS[self.index]; tx,ty=int(nx*w),int(ny*h); r=34
        self.canvas.create_oval(tx-r,ty-r,tx+r,ty+r,outline="#fff",width=3); self.canvas.create_oval(tx-6,ty-6,tx+6,ty+6,fill="#fff",outline="")
        if hand_center is not None:
            hx=int(max(0,min(1,hand_center[0]))*w); hy=int(max(0,min(1,hand_center[1]))*h); self.hand_trail.append((hx,hy)); self.hand_trail=self.hand_trail[-12:]
            if len(self.hand_trail)>=2:
                for i in range(1,len(self.hand_trail)):
                    x1,y1=self.hand_trail[i-1]; x2,y2=self.hand_trail[i]; shade=70+int(150*i/len(self.hand_trail)); c=f"#{shade:02x}{shade:02x}{shade:02x}"; self.canvas.create_line(x1,y1,x2,y2,fill=c,width=2)
            self.canvas.create_line(hx,hy,tx,ty,fill="#8a8f96",width=2,dash=(6,6)); hr=17; self.canvas.create_oval(hx-hr,hy-hr,hx+hr,hy+hr,outline="#fff",width=3); self.canvas.create_line(hx-25,hy,hx+25,hy,fill="#fff"); self.canvas.create_line(hx,hy-25,hx,hy+25,fill="#fff"); self.canvas.create_text(hx,hy+34,text="MÃO",fill="#fff",font=("Segoe UI",10,"bold"))
        else: self.hand_trail.clear()
        self.canvas.create_text(w//2,44,text=f"Mova a mão para: {label}",fill="white",font=("Segoe UI",20,"bold")); self.canvas.create_text(w//2,74,text="Círculo = alvo | Cruz = posição detectada",fill="#b8bcc2",font=("Segoe UI",10)); self.canvas.create_text(w//2,h-55,text=info,fill="#d0d3d6",font=("Segoe UI",12))
        bar_w=int(w*.45); bx=(w-bar_w)//2; by=h-30; self.canvas.create_rectangle(bx,by,bx+bar_w,by+8,outline="#555"); self.canvas.create_rectangle(bx,by,bx+int(bar_w*max(0,min(1,progress))),by+8,fill="white",outline="")
    def _tick(self):
        if not self.winfo_exists(): return
        state=self.runtime.state(); center=state.primary_center; now=time.monotonic()
        if center is None:
            self.last_centers.clear(); self.target_started=now; self._draw(0,"Mostre uma mão para a câmera."); self.after(50,self._tick); return
        self.last_centers.append(center); self.last_centers=self.last_centers[-14:]; stable=False
        if len(self.last_centers)>=10:
            stable=statistics.pstdev(p[0] for p in self.last_centers)<.018 and statistics.pstdev(p[1] for p in self.last_centers)<.018
        if not stable:
            self.target_started=now; self._draw(0,"Leve a cruz até o alvo e mantenha a mão estável.",center); self.after(50,self._tick); return
        elapsed=now-self.target_started; self._draw(elapsed/.75,"Segure a posição até completar a barra.",center)
        if elapsed>=.75:
            key=self.TARGETS[self.index][0]; self.samples[key]=list(self.last_centers[-10:]); self.index+=1; self.last_centers.clear(); self.hand_trail.clear(); self.target_started=now
            if self.index>=len(self.TARGETS):
                calibration=HandCalibration(**{k:HandCalibration.median(v) for k,v in self.samples.items()}); ok,msg=calibration.validate()
                if not ok:
                    messagebox.showerror("Calibração",msg,parent=self); self.index=0; self.samples={k:[] for k,*_ in self.TARGETS}
                else:
                    calibration.save(); self.runtime.command("reload_calibration"); self.on_done(); self.destroy(); return
        self.after(50,self._tick)


class MainApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__(); self.title("Controle Gestual V4.0 - Mãos e Cabeça")
        self.config_manager=ConfigManager(); cfg=self.config_manager.snapshot(); self.geometry(f"{cfg['ui']['window_width']}x{cfg['ui']['window_height']}"); self.minsize(940,640)
        self.runtime=GestureRuntime(self.config_manager); self.runtime.start(); self.preview_visible=bool(cfg["ui"].get("preview_visible",True)); self.photo=None; self.preview_seq=-1
        self.camera_var=tk.StringVar(); self.status_var=tk.StringVar(value="Inicializando"); self.detail_var=tk.StringVar(value="")
        self.module_var=tk.StringVar(value="Cabeça" if cfg.get("control",{}).get("module")=="head" else "Mãos")
        self._last_camera_indexes=(); self._last_control_enabled=None; self._runtime_preview_enabled=None
        self.current_view = "control"
        self._build(); self.protocol("WM_DELETE_WINDOW",self.close); self.bind("<FocusIn>",lambda _event:self.after_idle(self._sync_preview_processing)); self.after(80,self.refresh_ui)

    def _build(self):
        top=ttk.Frame(self,padding=10); top.pack(fill="x")
        ttk.Label(top,text="Câmera:").pack(side="left"); self.camera_combo=ttk.Combobox(top,textvariable=self.camera_var,state="readonly",width=7); self.camera_combo.pack(side="left",padx=(6,6)); self.camera_combo.bind("<<ComboboxSelected>>",self.change_camera)
        ttk.Button(top,text="Atualizar",command=lambda:self.runtime.command("refresh_cameras")).pack(side="left")
        ttk.Label(top,text="Módulo:").pack(side="left",padx=(10,3)); self.module_combo=ttk.Combobox(top,textvariable=self.module_var,values=["Mãos","Cabeça"],state="readonly",width=8); self.module_combo.pack(side="left"); self.module_combo.bind("<<ComboboxSelected>>",self.change_module)
        self.control_button=ttk.Button(top,text="Ativar controle",command=lambda:self.runtime.command("toggle_control")); self.control_button.pack(side="left",padx=6)
        self.movement_cal_button=ttk.Button(top,text="Calibrar movimento",command=self.open_calibration); self.movement_cal_button.pack(side="left",padx=3)
        self.gesture_cal_button=ttk.Button(top,text="Calibrar gestos",command=lambda:self.show_view("gesture_cal")); self.gesture_cal_button.pack(side="left",padx=3)
        self.head_cal_button=ttk.Button(top,text="Calibrar cabeça",command=self.open_head_calibration); self.head_cal_button.pack(side="left",padx=3)
        self.diagnostic_button=ttk.Button(top,text="Diagnóstico",command=lambda:self.show_view("diagnostics")); self.diagnostic_button.pack(side="left",padx=3)
        ttk.Button(top,text="Configurações",command=lambda:self.show_view("settings")).pack(side="left",padx=3)
        self.preview_button=ttk.Button(top,text="Ocultar vídeo" if self.preview_visible else "Mostrar vídeo",command=self.toggle_preview); self.preview_button.pack(side="right")

        info=ttk.Frame(self,padding=(10,0,10,8)); info.pack(fill="x"); ttk.Label(info,textvariable=self.status_var,font=("Segoe UI",13,"bold")).pack(anchor="w"); ttk.Label(info,textvariable=self.detail_var).pack(anchor="w",pady=(2,0))
        self.content=ttk.Frame(self); self.content.pack(fill="both",expand=True)
        self.control_view=ttk.Frame(self.content)
        self.settings_view=SettingsPanel(self.content,self.config_manager,self.runtime,lambda:self.show_view("control"))
        self.diagnostics_view=DiagnosticsPanel(self.content,self.config_manager,lambda:self.show_view("control"))
        self.gesture_cal_view=GestureCalibrationPanel(self.content,self.runtime,self.config_manager,lambda:self.show_view("control"))
        self.views={"control":self.control_view,"settings":self.settings_view,"diagnostics":self.diagnostics_view,"gesture_cal":self.gesture_cal_view}

        self.preview_frame=ttk.Frame(self.control_view,padding=10); self.preview_label=ttk.Label(self.preview_frame,anchor="center"); self.preview_label.pack(fill="both",expand=True)
        self.footer=ttk.Label(self.control_view,text="Tracking e preview são independentes. Ocultar o vídeo libera ainda mais CPU.",anchor="center"); self.footer.pack(side="bottom",fill="x",padx=10,pady=8)
        if self.preview_visible: self.preview_frame.pack(fill="both",expand=True,before=self.footer)
        self._update_module_controls("head" if self.module_var.get()=="Cabeça" else "hands")
        self.show_view("control")

    def show_view(self,name):
        for view in self.views.values(): view.pack_forget()
        if name=="settings": self.settings_view.reload_from_disk()
        self.current_view = name
        # Preview é caro para a UI; fora da tela principal ele é suspenso temporariamente.
        self._sync_preview_processing()
        if name == "gesture_cal":
            self.runtime.command("set_control", False)
        self.views[name].pack(fill="both",expand=True)

    def change_camera(self,_event=None):
        value=self.camera_var.get().strip()
        if value:
            index=int(value); cfg=self.config_manager.snapshot(); cfg["camera"]["preferred_index"]=index; self.config_manager.replace(cfg); self.runtime.command("select_camera",index)

    def change_module(self, _event=None):
        module = "head" if self.module_var.get() == "Cabeça" else "hands"
        cfg = self.config_manager.snapshot(); cfg.setdefault("control", {})["module"] = module
        self.config_manager.replace(cfg); self.runtime.command("reload_config")
        self._update_module_controls(module)

    def _update_module_controls(self, module):
        head = module == "head"
        if head:
            self.movement_cal_button.pack_forget(); self.gesture_cal_button.pack_forget()
            self.head_cal_button.pack(side="left", padx=3, before=self.diagnostic_button)
        else:
            self.head_cal_button.pack_forget()
            self.movement_cal_button.pack(side="left", padx=3, before=self.diagnostic_button)
            self.gesture_cal_button.pack(side="left", padx=3, before=self.diagnostic_button)
        self.footer.configure(text=("Gire ou incline o rosto para mover; volte ao centro para parar." if head else "Tracking e preview são independentes. Ocultar o vídeo libera ainda mais CPU."))

    def open_head_calibration(self):
        state = self.runtime.state()
        if not state.face_detected:
            messagebox.showwarning("Calibrar cabeça", "Olhe para a câmera e aguarde o rosto ser detectado.", parent=self)
            return
        HeadCalibrationWindow(self, self.runtime, self.config_manager, lambda: self.settings_view.reload_from_disk())

    def toggle_preview(self):
        self.preview_visible=not self.preview_visible; cfg=self.config_manager.snapshot(); cfg["ui"]["preview_visible"]=self.preview_visible; self.config_manager.replace(cfg); self._sync_preview_processing()
        if self.preview_visible:
            self.preview_frame.pack(fill="both",expand=True,before=self.footer); self.preview_button.configure(text="Ocultar vídeo")
        else:
            self.preview_frame.pack_forget(); self.preview_button.configure(text="Mostrar vídeo"); self.photo=None; self.preview_label.configure(image="")

    def open_calibration(self):
        self.runtime.command("set_control",False); CalibrationWindow(self,self.runtime,lambda:None)

    def _sync_preview_processing(self):
        foreground=is_foreground_window(self.winfo_id()) and self.state()!="iconic"
        enabled=bool(self.preview_visible and self.current_view=="control" and foreground)
        if enabled!=self._runtime_preview_enabled:
            self.runtime.command("preview_runtime",enabled); self._runtime_preview_enabled=enabled
        return foreground

    def refresh_ui(self):
        foreground=self._sync_preview_processing()
        state=self.runtime.state(); indexes=tuple(str(i) for i in state.camera_indexes)
        if indexes!=self._last_camera_indexes: self.camera_combo["values"]=indexes; self._last_camera_indexes=indexes
        if state.active_camera is not None and self.camera_var.get()!=str(state.active_camera): self.camera_var.set(str(state.active_camera))
        if self.status_var.get()!=state.message: self.status_var.set(state.message)
        if state.control_module == "head":
            detail=f"FPS tracking {state.fps:.1f} | rosto {'detectado' if state.face_detected else 'não detectado'} | yaw {DiagnosticsPanel._fmt(state.head_yaw_degrees,1)}° | pitch {DiagnosticsPanel._fmt(state.head_pitch_degrees,1)}° | velocidade {state.head_velocity_x:+.0f}, {state.head_velocity_y:+.0f} px/s"
        else:
            detail=f"FPS tracking {state.fps:.1f} | mãos {state.hand_count} | 1M {state.one_hand_gesture}/{state.one_phase} | composto {state.compound_gesture} | 2M {state.two_hand_gesture} | ação {state.active_action}"
        if self.detail_var.get()!=detail: self.detail_var.set(detail)
        if self._last_control_enabled!=state.control_enabled:
            self.control_button.configure(text="Pausar controle" if state.control_enabled else "Ativar controle"); self._last_control_enabled=state.control_enabled
        if self.current_view == "diagnostics":
            self.diagnostics_view.update_state(state)
        if self._runtime_preview_enabled:
            seq,preview=self.runtime.preview(self.preview_seq)
            if seq!=self.preview_seq:
                self.preview_seq=seq
                if preview is None:
                    self.photo=None; self.preview_label.configure(image="")
                else:
                    frame=cv2.cvtColor(preview,cv2.COLOR_BGR2RGB); h,w=frame.shape[:2]; max_w=max(320,self.winfo_width()-40); max_h=max(240,self.winfo_height()-180); scale=min(max_w/w,max_h/h,1.7); nw,nh=max(1,int(w*scale)),max(1,int(h*scale)); frame=cv2.resize(frame,(nw,nh),interpolation=cv2.INTER_LINEAR) if (nw,nh)!=(w,h) else frame; image=Image.fromarray(frame); self.photo=ImageTk.PhotoImage(image=image); self.preview_label.configure(image=self.photo)
        # Em segundo plano, a UI só verifica quando deve voltar; o tracking
        # permanece independente e com prioridade elevada.
        self.after(80 if foreground else 250,self.refresh_ui)

    def close(self):
        self.runtime.stop(); self.destroy()


if __name__=="__main__":
    MainApp().mainloop()
