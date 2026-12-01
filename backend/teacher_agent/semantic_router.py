"""Vector Semantic Router на эмбеддингах (Giga-Embeddings-480M + Cosine Similarity + Softmax)."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
import threading
import time
from typing import Any, Awaitable, Callable

import numpy as np

from .. import fast_json as json

from .chunk_uploads import _write_json_atomic
from .course_advisor import (
    detect_command_intent,
    is_announcement_query,
    is_publish_assignment_query,
    select_mcp_tool_for_query,
)
from .temporal import has_temporal_schedule_cue

DEFAULT_TEMPERATURE = 0.05
HIGH_PROB_THRESHOLD = 0.72
HIGH_MARGIN_THRESHOLD = 0.15
HIGH_COSINE_THRESHOLD = 0.42
MED_PROB_THRESHOLD = 0.42
MED_COSINE_THRESHOLD = 0.34

INTENT_TO_TOOL: dict[str, tuple[str | None, str | None]] = {
    "schedule": ("show_schedule_card", "@расписание"),
    "search_course": ("show_course_requirements", "@поиск"),
    "create_assignment": ("prepare_assignment_proposal", "@задание"),
    "publish_assignment": ("prepare_publish", None),
    "announcement": ("prepare_announcement", None),
    "slides_pptx": ("export_presentation", None),
    "review_submission": ("review_submission", None),
    "smalltalk": (None, None),
}

INTENT_ANCHORS: dict[str, tuple[str, ...]] = {
    "schedule": (
        "Покажи моё расписание занятий и пар",
        "Что у меня сегодня, завтра или послезавтра?",
        "Какие у меня дела и планы на ближайшие дни и выходные?",
        "Что у меня было вчера, позавчера и на прошлой неделе?",
        "Какие пары и занятия у меня в этом месяце, прошлом месяце или через год?",
        "Какая у меня нагрузка и какое у меня будущее завтра по делам?",
        "Что у меня на неделе, в пятницу, через месяц или через 38 лет?",
        "Покажи пары и занятия на конкретную дату 5 декабря",
        "Когда ближайшая пара и во сколько занятие?",
        "Мои дела покажи, че по планам и расписанию",
        "Что запланировано на 2030 год или через много лет?",
    ),
    "search_course": (
        "Что требуется для практики по JOIN и какие критерии?",
        "Найди методичку, материалы курса и формат сдачи",
        "Какой срок сдачи, дедлайн и шкала оценивания задания?",
        "Где найти требования кафедры по курсу и теме?",
        "Что нужно сдавать студентам по лабораторной работе?",
        "Поищи информацию в материалах курса про агрегацию и SQL",
    ),
    "create_assignment": (
        "Подготовь практику или задание по теме для группы",
        "Накидай задач и упражнений по SQL JOIN для ИС-21",
        "Создай домашнее задание, лабораторную или тест",
        "Составь план занятия на 90 минут и задание со шкалой",
        "Придумай практическое занятие для студентов по Python",
        "Собери задачи для контрольной работы",
    ),
    "publish_assignment": (
        "Опубликуй это задание для группы ИС-21",
        "Открой скрытое задание или тему курса студентам",
        "Задай срок сдачи и опубликуй черновик",
        "Выложи подготовленную практику группе",
        "Установи дедлайн 06.12.2026 и подготовь публикацию",
    ),
    "announcement": (
        "Сделай объявление для группы ИС-21",
        "Напиши оповещение или сообщение студентам о переносе пары",
        "Подготовь текст объявления в чат группы, WhatsApp и Telegram",
        "Предупреди группу о контрольной и дедлайне",
        "Отправь уведомление студентам об изменении расписания",
    ),
    "slides_pptx": (
        "Сделай слайды или презентацию PPTX к этой практике",
        "Экспортируй презентацию PowerPoint по теме или модулю",
        "Собери слайды для занятия по SQL JOIN",
        "Сгенерируй презентацию по всему модулю курса",
    ),
    "review_submission": (
        "Проверь домашнюю работу студента по критериям",
        "Разбери приложенный SQL-файл и поставь предварительную оценку",
        "Подготовь отзыв на сданную работу студента",
        "Оцени решение практики студента и найди ошибки",
    ),
    "smalltalk": (
        "Привет, как у тебя дела?",
        "Здравствуйте, доброе утро, спасибо за помощь",
        "Кто ты такой и что ты умеешь делать?",
        "Объясни студентам простыми словами разницу между INNER JOIN и LEFT JOIN",
        "Расскажи анекдот или сколько будет 2 плюс 2",
        "Как работает индексация в PostgreSQL в теории?",
        "Помоги понять как лучше подготовиться к экзамену",
        "Помоги мне написать резюме, сопроводительное письмо или текст",
        "Помоги мне сделать что-нибудь полезное, придумай идею или совет",
        "Напиши письмо, эссе, пост, перевод на английский или отредактируй текст",
        "Помоги написать код на Python, JavaScript или объяснить алгоритм",
        "Расскажи простыми словами о любой теме из жизни, науки или карьеры",
    ),
}

_MEM_CACHE_LOCK = threading.RLock()
_ANCHOR_MEM_CACHE: dict[str, tuple[np.ndarray, list[str], list[str]]] = {}


@dataclass(frozen=True)
class RouteDecision:
    """Результат вероятностной маршрутизации пользовательского запроса."""

    intent: str
    tool: str | None
    command_alias: str | None
    probability: float
    margin: float
    top_cosine: float
    zone: str
    engine: str
    scores: dict[str, float]
    duration_ms: int = 0

    def to_public_dict(self) -> dict[str, Any]:
        ranked = sorted(self.scores.items(), key=lambda kv: kv[1], reverse=True)
        return {
            "intent": self.intent,
            "tool": self.tool,
            "commandAlias": self.command_alias,
            "probability": round(float(self.probability), 4),
            "margin": round(float(self.margin), 4),
            "topCosine": round(float(self.top_cosine), 4),
            "zone": self.zone,
            "engine": self.engine,
            "durationMs": int(self.duration_ms),
            "topScores": [
                {"intent": k, "probability": round(float(v), 4)}
                for k, v in ranked[:3]
            ],
        }


def compute_softmax_routing(
    query_vec: np.ndarray,
    anchor_matrix: np.ndarray,
    anchor_labels: list[str],
    classes: list[str],
    *,
    temperature: float = DEFAULT_TEMPERATURE,
    high_prob_threshold: float = HIGH_PROB_THRESHOLD,
    high_margin_threshold: float = HIGH_MARGIN_THRESHOLD,
    high_cosine_threshold: float = HIGH_COSINE_THRESHOLD,
    med_prob_threshold: float = MED_PROB_THRESHOLD,
    med_cosine_threshold: float = MED_COSINE_THRESHOLD,
) -> RouteDecision:
    """Вычисляет вероятности интентов через косинусное сходство и температурный softmax."""
    q = np.asarray(query_vec, dtype=np.float32).reshape(-1)
    q_norm = float(np.linalg.norm(q))
    if q_norm <= 1e-8 or anchor_matrix.size == 0 or not classes:
        return RouteDecision(
            intent="smalltalk",
            tool=None,
            command_alias=None,
            probability=1.0,
            margin=1.0,
            top_cosine=0.0,
            zone="low",
            engine="giga_embeddings",
            scores={"smalltalk": 1.0},
        )
    q_unit = q / q_norm
    sims = np.asarray(anchor_matrix @ q_unit, dtype=np.float64)

    class_cos: list[float] = []
    for cls in classes:
        idxs = [i for i, lbl in enumerate(anchor_labels) if lbl == cls]
        if not idxs:
            class_cos.append(0.0)
            continue
        cls_sims = np.sort(sims[idxs])[::-1]
        top1 = float(cls_sims[0])
        top2 = float(cls_sims[1]) if len(cls_sims) > 1 else top1
        class_cos.append(0.65 * top1 + 0.35 * top2)

    vals = np.asarray(class_cos, dtype=np.float64)
    tau = max(1e-4, float(temperature))
    logits = (vals - float(np.max(vals))) / tau
    exp_logits = np.exp(logits)
    probs = exp_logits / float(np.sum(exp_logits))

    order = np.argsort(probs)[::-1]
    best_idx = int(order[0])
    second_idx = int(order[1]) if len(order) > 1 else best_idx
    best_cls = classes[best_idx]
    p1 = float(probs[best_idx])
    p2 = float(probs[second_idx]) if len(order) > 1 else 0.0
    margin = max(0.0, p1 - p2)
    top_cos = float(vals[best_idx])

    if p1 >= high_prob_threshold and margin >= high_margin_threshold and top_cos >= high_cosine_threshold:
        zone = "high"
    elif p1 >= med_prob_threshold and top_cos >= med_cosine_threshold:
        zone = "medium"
    else:
        zone = "low"

    tool_name, cmd_alias = INTENT_TO_TOOL.get(best_cls, (None, None))
    scores_map = {classes[i]: float(probs[i]) for i in range(len(classes))}
    return RouteDecision(
        intent=best_cls,
        tool=tool_name,
        command_alias=cmd_alias,
        probability=p1,
        margin=margin,
        top_cosine=top_cos,
        zone=zone,
        engine="giga_embeddings",
        scores=scores_map,
    )


def _anchors_fingerprint(embeddings_model: str, anchors: dict[str, tuple[str, ...]]) -> str:
    payload = json.dumps({"model": embeddings_model, "anchors": anchors}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def _char_ngrams_vec(text: str, *, buckets: int = 512) -> np.ndarray:
    norm = re.sub(r"\s+", " ", f" {str(text or '').lower().replace('ё', 'е').strip()} ")
    vec = np.zeros(buckets, dtype=np.float32)
    if len(norm.strip()) < 1:
        return vec
    if len(norm) < 3:
        h = int.from_bytes(hashlib.blake2b(norm.encode("utf-8"), digest_size=4).digest(), "little") % buckets
        vec[h] += 1.0
        return vec
    for i in range(len(norm) - 2):
        tri = norm[i : i + 3]
        h = int.from_bytes(hashlib.blake2b(tri.encode("utf-8"), digest_size=4).digest(), "little") % buckets
        vec[h] += 1.0
    nrm = float(np.linalg.norm(vec))
    if nrm > 1e-8:
        vec /= nrm
    return vec


def _normalize_query_key(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip().lower().replace("ё", "е"))


class VectorSemanticRouter:
    """Гибридный векторный маршрутизатор намерений (эмбеддинги + softmax + локальный фоллбэк)."""

    def __init__(
        self,
        *,
        cache_path: Path | None = None,
        embeddings_model: str = "ai-sage/Giga-Embeddings-instruct-480M",
        temperature: float = DEFAULT_TEMPERATURE,
        anchors: dict[str, tuple[str, ...]] | None = None,
    ) -> None:
        self.cache_path = Path(cache_path) if cache_path is not None else None
        self.embeddings_model = str(embeddings_model or "ai-sage/Giga-Embeddings-instruct-480M").strip()
        self.temperature = float(temperature)
        self.anchors = anchors or INTENT_ANCHORS
        self._fingerprint = _anchors_fingerprint(self.embeddings_model, self.anchors)
        self._query_cache: OrderedDict[str, np.ndarray] = OrderedDict()
        self._query_cache_lock = threading.Lock()
        self._local_anchor_pack: tuple[np.ndarray, list[str], list[str]] | None = None

    def _get_flat_anchors(self) -> tuple[list[str], list[str], list[str]]:
        classes = list(self.anchors.keys())
        texts: list[str] = []
        labels: list[str] = []
        for cls in classes:
            for sample in self.anchors[cls]:
                texts.append(sample)
                labels.append(cls)
        return texts, labels, classes

    def _try_load_anchors_from_disk(
        self,
        expected_texts: list[str],
        labels: list[str],
        classes: list[str],
    ) -> tuple[np.ndarray, list[str], list[str]] | None:
        if self.cache_path is None or not self.cache_path.is_file():
            return None
        try:
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
        except Exception:
            return None
        if not isinstance(data, dict) or data.get("fingerprint") != self._fingerprint:
            return None
        vecs = data.get("vectors")
        if not isinstance(vecs, list) or len(vecs) != len(expected_texts):
            return None
        try:
            mat = np.asarray(vecs, dtype=np.float32)
            if mat.ndim != 2 or mat.shape[0] != len(expected_texts) or mat.shape[1] < 8:
                return None
            norms = np.maximum(np.linalg.norm(mat, axis=1, keepdims=True), 1e-8)
            mat = mat / norms
            return mat, labels, classes
        except Exception:
            return None

    def _save_anchors_to_disk(self, mat: np.ndarray) -> None:
        if self.cache_path is None:
            return
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            _write_json_atomic(
                self.cache_path,
                {
                    "fingerprint": self._fingerprint,
                    "embeddingsModel": self.embeddings_model,
                    "vectors": mat.tolist(),
                },
            )
        except Exception:
            return

    async def _ensure_anchors(
        self,
        embed_fn: Callable[[list[str]], Awaitable[list[list[float]] | None]],
    ) -> tuple[np.ndarray, list[str], list[str]] | None:
        with _MEM_CACHE_LOCK:
            cached = _ANCHOR_MEM_CACHE.get(self._fingerprint)
            if cached is not None:
                return cached

        texts, labels, classes = self._get_flat_anchors()
        disk_pack = self._try_load_anchors_from_disk(texts, labels, classes)
        if disk_pack is not None:
            with _MEM_CACHE_LOCK:
                _ANCHOR_MEM_CACHE[self._fingerprint] = disk_pack
            return disk_pack

        raw_vecs = await embed_fn(texts)
        if not raw_vecs or len(raw_vecs) != len(texts):
            return None
        try:
            mat = np.asarray(raw_vecs, dtype=np.float32)
            if mat.ndim != 2 or mat.shape[0] != len(texts) or mat.shape[1] < 8:
                return None
            norms = np.maximum(np.linalg.norm(mat, axis=1, keepdims=True), 1e-8)
            mat = mat / norms
        except Exception:
            return None

        self._save_anchors_to_disk(mat)
        pack = (mat, labels, classes)
        with _MEM_CACHE_LOCK:
            _ANCHOR_MEM_CACHE[self._fingerprint] = pack
        return pack

    async def _embed_query(
        self,
        clean_query: str,
        embed_fn: Callable[[list[str]], Awaitable[list[list[float]] | None]],
    ) -> np.ndarray | None:
        key = _normalize_query_key(clean_query)
        if not key:
            return None
        with self._query_cache_lock:
            cached = self._query_cache.get(key)
            if cached is not None:
                self._query_cache.move_to_end(key)
                return cached

        raw = await embed_fn([clean_query])
        if not raw or len(raw) < 1 or not raw[0]:
            return None
        try:
            vec = np.asarray(raw[0], dtype=np.float32).reshape(-1)
            nrm = float(np.linalg.norm(vec))
            if nrm <= 1e-8:
                return None
            vec = vec / nrm
        except Exception:
            return None

        with self._query_cache_lock:
            self._query_cache[key] = vec
            self._query_cache.move_to_end(key)
            while len(self._query_cache) > 256:
                self._query_cache.popitem(last=False)
        return vec

    def _get_local_anchor_pack(self) -> tuple[np.ndarray, list[str], list[str]]:
        if self._local_anchor_pack is not None:
            return self._local_anchor_pack
        texts, labels, classes = self._get_flat_anchors()
        mat = np.stack([_char_ngrams_vec(t) for t in texts], axis=0)
        self._local_anchor_pack = (mat, labels, classes)
        return self._local_anchor_pack

    @staticmethod
    def _explicit_short_circuit(
        text: str,
        *,
        has_files: bool = False,
        duration_ms: int = 0,
    ) -> RouteDecision | None:
        clean = re.sub(r"\s+", " ", str(text or "")).strip()
        if has_files:
            return RouteDecision(
                intent="review_submission",
                tool="review_submission",
                command_alias=None,
                probability=1.0,
                margin=1.0,
                top_cosine=1.0,
                zone="high",
                engine="explicit_command",
                scores={"review_submission": 1.0},
                duration_ms=duration_ms,
            )
        cmd_info = detect_command_intent(clean, has_files=False)
        if cmd_info.get("command") and not cmd_info.get("auto"):
            cmd = str(cmd_info["command"])
            if cmd == "@расписание":
                intent = "schedule"
            elif cmd == "@поиск":
                intent = "search_course"
            else:
                intent = "create_assignment"
            tool_name, alias = INTENT_TO_TOOL[intent]
            return RouteDecision(
                intent=intent,
                tool=tool_name,
                command_alias=alias,
                probability=1.0,
                margin=1.0,
                top_cosine=1.0,
                zone="high",
                engine="explicit_command",
                scores={intent: 1.0},
                duration_ms=duration_ms,
            )
        return None

    def classify_local(
        self,
        text: str,
        *,
        has_files: bool = False,
        agent_mode: str = "work",
        active_draft_id: str | None = None,
    ) -> RouteDecision:
        """Локальный фоллбэк: char 3-gram косинусный softmax + сигналы временных выражений/правил."""
        t0 = time.monotonic()
        short = self._explicit_short_circuit(text, has_files=has_files, duration_ms=0)
        if short is not None:
            return short

        clean = re.sub(r"\s+", " ", str(text or "")).strip()
        low = clean.lower().replace("ё", "е")

        if any(k in low for k in ("слайд", "презентац", "pptx")):
            return RouteDecision(
                intent="slides_pptx",
                tool="export_presentation",
                command_alias=None,
                probability=0.95,
                margin=0.9,
                top_cosine=0.8,
                zone="high",
                engine="lexical_fallback",
                scores={"slides_pptx": 0.95},
                duration_ms=max(1, int(round((time.monotonic() - t0) * 1000))),
            )

        if is_announcement_query(clean):
            return RouteDecision(
                intent="announcement",
                tool="prepare_announcement",
                command_alias=None,
                probability=0.92,
                margin=0.84,
                top_cosine=0.78,
                zone="high",
                engine="lexical_fallback",
                scores={"announcement": 0.92},
                duration_ms=max(1, int(round((time.monotonic() - t0) * 1000))),
            )

        if is_publish_assignment_query(clean, active_draft_id=active_draft_id):
            return RouteDecision(
                intent="publish_assignment",
                tool="prepare_publish",
                command_alias=None,
                probability=0.9,
                margin=0.8,
                top_cosine=0.75,
                zone="high",
                engine="lexical_fallback",
                scores={"publish_assignment": 0.9},
                duration_ms=max(1, int(round((time.monotonic() - t0) * 1000))),
            )

        routed = select_mcp_tool_for_query(clean, agent_mode=agent_mode, has_files=has_files)
        if routed.get("tool") in {"show_schedule_card", "get_schedule"} or has_temporal_schedule_cue(clean):
            return RouteDecision(
                intent="schedule",
                tool="show_schedule_card",
                command_alias="@расписание",
                probability=0.88,
                margin=0.76,
                top_cosine=0.72,
                zone="high",
                engine="lexical_fallback",
                scores={"schedule": 0.88},
                duration_ms=max(1, int(round((time.monotonic() - t0) * 1000))),
            )

        if routed.get("tool") == "prepare_assignment_proposal":
            return RouteDecision(
                intent="create_assignment",
                tool="prepare_assignment_proposal",
                command_alias="@задание",
                probability=0.88,
                margin=0.76,
                top_cosine=0.72,
                zone="high",
                engine="lexical_fallback",
                scores={"create_assignment": 0.88},
                duration_ms=max(1, int(round((time.monotonic() - t0) * 1000))),
            )

        if routed.get("tool") in {"show_course_requirements", "search_course"}:
            return RouteDecision(
                intent="search_course",
                tool="show_course_requirements",
                command_alias="@поиск",
                probability=0.86,
                margin=0.72,
                top_cosine=0.7,
                zone="high",
                engine="lexical_fallback",
                scores={"search_course": 0.86},
                duration_ms=max(1, int(round((time.monotonic() - t0) * 1000))),
            )

        mat, labels, classes = self._get_local_anchor_pack()
        q_vec = _char_ngrams_vec(clean)
        decision = compute_softmax_routing(
            q_vec,
            mat,
            labels,
            classes,
            temperature=0.08,
            high_prob_threshold=0.65,
            high_margin_threshold=0.12,
            high_cosine_threshold=0.28,
            med_prob_threshold=0.35,
            med_cosine_threshold=0.18,
        )
        return RouteDecision(
            intent=decision.intent,
            tool=decision.tool,
            command_alias=decision.command_alias,
            probability=decision.probability,
            margin=decision.margin,
            top_cosine=decision.top_cosine,
            zone=decision.zone,
            engine="lexical_fallback",
            scores=decision.scores,
            duration_ms=max(1, int(round((time.monotonic() - t0) * 1000))),
        )

    async def classify(
        self,
        text: str,
        *,
        embed_fn: Callable[[list[str]], Awaitable[list[list[float]] | None]],
        has_files: bool = False,
        agent_mode: str = "work",
        active_draft_id: str | None = None,
    ) -> RouteDecision:
        """Классифицирует запрос преподавателя через Giga-Embeddings + softmax с локальным фоллбэком."""
        t0 = time.monotonic()
        short = self._explicit_short_circuit(text, has_files=has_files, duration_ms=1)
        if short is not None:
            return short

        clean = re.sub(r"\s+", " ", str(text or "")).strip()
        if not clean:
            return self.classify_local(text, has_files=has_files, agent_mode=agent_mode, active_draft_id=active_draft_id)

        try:
            pack = await self._ensure_anchors(embed_fn)
            if pack is None:
                return self.classify_local(text, has_files=has_files, agent_mode=agent_mode, active_draft_id=active_draft_id)
            q_vec = await self._embed_query(clean, embed_fn)
            if q_vec is None:
                return self.classify_local(text, has_files=has_files, agent_mode=agent_mode, active_draft_id=active_draft_id)
        except Exception:
            return self.classify_local(text, has_files=has_files, agent_mode=agent_mode, active_draft_id=active_draft_id)

        mat, labels, classes = pack
        decision = compute_softmax_routing(
            q_vec,
            mat,
            labels,
            classes,
            temperature=self.temperature,
        )
        dt_ms = max(1, int(round((time.monotonic() - t0) * 1000)))
        return RouteDecision(
            intent=decision.intent,
            tool=decision.tool,
            command_alias=decision.command_alias,
            probability=decision.probability,
            margin=decision.margin,
            top_cosine=decision.top_cosine,
            zone=decision.zone,
            engine="giga_embeddings",
            scores=decision.scores,
            duration_ms=dt_ms,
        )
