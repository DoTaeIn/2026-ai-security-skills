"""실시간 판정 엔진: 1초에 한 번 step()을 부르면 그 초까지의 트래픽만 보고 모델이 직접 판정한다.

규칙은 staged.py(단계별 계층형), 사건·위험도·소리 묶기는 alerting.py와 같다(같은 함수를 그대로 부른다).
트래픽은 live_prepare.py가 학습에서 뺀 DataSense의 실제 기록이며, 패킷을 수집하지는 않는다.
k초 윈도우는 DataSense의 k초 행 중 시작 시각이 가장 가까운 것을 쓴다(근사). 정상과 공격이 섞인 윈도우는 값 없음으로 둔다.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from alerting import QUIET, build_incidents, device_importance, group_sounds  # noqa: E402
from factory_scenario import DEVICES  # noqa: E402
from preprocess import ROOT, make_features  # noqa: E402

LIVE = ROOT / "artifacts" / "live"
POLICY = ROOT / "artifacts" / "scenario" / "policy_staged.json"
SAFE = 0.60  # staged.py와 같은 값
MAXLEN = 10


class Feed:
    """흘려 보낼 트래픽. (장비, 기록, 시작 초, 길이)로 k초 행을 찾는다."""

    def __init__(self):
        f = joblib.load(LIVE / "feed.joblib")
        self.feats, self.classes, self.normal, self.rows = f["feats"], f["classes"], f["normal"], f["rows"]
        self.ix: dict = {k: {} for k in self.rows}
        for k, r in self.rows.items():
            for key, g in r["info"].groupby(["device_name", "label_full"], observed=True):
                g = g.sort_values("sec")
                self.ix[k][key] = (g.sec.values, g.index.values)
        one = self.rows[1]["info"]
        ben = one[one.label2 == "benign"]
        self.benign, self.t0 = str(ben.label_full.iloc[0]), int(ben.sec.min())
        self.T = int(ben.sec.max()) - self.t0 + 1
        # 연속 10초 이상 이어진 공격 기록: runs[장비][종류] = [(기록, 변형, 첫 초, 마지막 초 + 1)]
        self.runs: dict = {}
        for (dev, lf), g in one[one.label2 != "benign"].groupby(["device_name", "label_full"], observed=True):
            s = np.sort(g.sec.values)
            for c in np.split(s, np.flatnonzero(np.diff(s) != 1) + 1):
                if len(c) >= MAXLEN:
                    self.runs.setdefault(dev, {}).setdefault(g.label2.iloc[0], []).append((lf, g.label4.iloc[0], int(c[0]), int(c[-1]) + 1))

    def find(self, k: int, dev: str, lf: str, start: int) -> int | None:
        s, idx = self.ix[k].get((dev, lf), (np.empty(0), None))
        if not len(s):
            return None
        j = min(int(np.searchsorted(s, start)), len(s) - 1)
        i = max(j - 1, 0)
        if abs(s[i] - start) <= abs(s[j] - start):
            j = i
        row = int(idx[j])
        return row if abs(s[j] - start) < k and not self.rows[k]["zero"][row] else None


class Engine:
    def __init__(self, feed: Feed, seed: int | None = None):
        self.F, self.devs = feed, list(DEVICES)
        self.M = {k: (joblib.load(LIVE / f"binary_{k}s.joblib"), joblib.load(LIVE / f"multi_{k}s.joblib")) for k in feed.rows}
        self.P = json.loads(POLICY.read_text(encoding="utf-8"))["approx_10"]
        self.ben = feed.classes.index("benign")
        self.rng = np.random.RandomState(seed)
        self.reset()
        for k in self.M:  # 첫 판정이 느리지 않게 한 번씩 불러 둔다
            self._predict(k, [0], 0), self._predict(k, [0], 1)

    def reset(self) -> None:
        n, T = len(self.devs), self.F.T
        self.t = 0  # 다음에 처리할 초
        self.own = np.full((n, T), -1)  # 그 초를 차지한 공격 번호, 없으면 -1
        self.on = np.zeros((n, T), bool)
        self.best, self.stage = np.full((n, T), np.nan), np.zeros((n, T), np.int8)
        self.E = np.full((n, T, len(self.F.classes)), np.nan)
        self.traces: dict[tuple[int, int], list] = {}
        self.pending: list[tuple[int, int]] = []  # (장비, 의심이 시작된 초)
        self.held: list[tuple[int, int]] = []     # 10초까지 의심으로 남아 주변 경보를 확인 중
        self.attacks: list[dict] = []
        self.incidents: list[dict] = []
        self.inc_id: dict = {}
        self.rings: list[dict] = []
        self.sounds: list[dict] = []
        self.caution: list[dict] = []
        self.last_caution: dict = {}
        self.ms, self.calls = 0.0, 0

    # ---------- 공격 넣기 ----------
    def inject(self, kind: str, dev: str | None = None, dur: int | None = None, exact: tuple | None = None) -> dict:
        """다음 초부터 공격을 흘려 보낸다. 그 장비가 실제로 받은 기록만 쓴다. exact=(기록, 변형, 시작 초)는 검증용."""
        dur = int(dur or self.rng.randint(1, MAXLEN + 1))
        if not 1 <= dur <= MAXLEN:
            raise ValueError("공격 길이는 1~10초만 됩니다")
        if self.t + dur > self.F.T:
            raise ValueError("시연 시간이 얼마 남지 않았습니다. 처음부터 다시 시작하세요")
        free = [d for d in self.devs if kind in self.F.runs.get(d, {}) and (self.own[self.devs.index(d), self.t:] < 0).all()]
        if dev is None:
            if not free:
                raise ValueError("지금 이 공격을 받을 수 있는 장비가 없습니다")
            dev = free[self.rng.randint(len(free))]
        elif exact is None and dev not in free:
            raise ValueError("이 장비는 이미 공격받고 있거나, 이 공격의 기록이 없습니다")
        if exact is None:
            rs = self.F.runs[dev][kind]
            lf, variant, lo, hi = rs[self.rng.randint(len(rs))]
            exact = (lf, variant, int(self.rng.randint(lo, hi - dur + 1)))
        i, s = self.devs.index(dev), self.t
        a = {"d": i, "s": s, "e": s + dur, "type": kind, "det": -1, "variant": exact[1], "source": exact[0], "source_sec": exact[2]}
        self.own[i, s:s + dur] = len(self.attacks)
        self.attacks.append(a)
        return a

    # ---------- 트래픽과 모델 ----------
    def _row(self, k: int, i: int, o: int) -> int | None:
        """장비 i의 [o, o+k) 윈도우에 해당하는 k초 행."""
        own = self.own[i, o:o + k]
        if (own != own[0]).any():
            return None
        if own[0] < 0:
            return self.F.find(k, self.devs[i], self.F.benign, self.F.t0 + o)
        a = self.attacks[own[0]]
        return self.F.find(k, self.devs[i], a["source"], a["source_sec"] + o - a["s"])

    def _predict(self, k: int, rows: list[int], which: int) -> np.ndarray:
        m = self.M[k][which]
        X = make_features(pd.DataFrame(self.F.rows[k]["X"][rows], columns=self.F.feats), self.F.feats)
        self.calls += len(rows)
        return m["model"].predict_proba(X[m["features"]])

    def attack_rows(self, a: dict) -> list:
        out = []
        for j in range(a["e"] - a["s"]):
            r = self.F.find(1, self.devs[a["d"]], a["source"], a["source_sec"] + j)
            out.append(None if r is None else self.F.rows[1]["X"][r])
        return out

    # ---------- 1초 처리 ----------
    def step(self) -> None:
        if self.t >= self.F.T:
            return
        clock, s, self.calls = time.perf_counter(), self.t, 0
        todo: dict[int, list] = {}
        for i in range(len(self.devs)):
            r = self._row(1, i, s)
            self.on[i, s] = r is not None
            if r is not None:  # 무트래픽인 초에서는 시작하지 않는다
                todo.setdefault(1, []).append((i, s, r))
        # Retain only active paths. Expose the actual model outputs to the monitor.
        self.traces = {key: self.traces[key] for key in self.pending}
        still = []
        for i, o in self.pending:
            k = s - o + 1
            r = self._row(k, i, o)
            if r is not None:
                todo.setdefault(k, []).append((i, o, r))
            else:
                self.traces[(i, o)].append(None)
                still.append((i, o))  # 값 없는 윈도우는 판정하지 않고 다음 단계로
        P, hot = self.P, set()
        for k in sorted(todo):
            w = todo[k]
            q = self._predict(k, [x[2] for x in w], 0)[:, 1]
            need = np.flatnonzero(q >= P["low"])
            pm = np.full((len(w), len(self.F.classes)), np.nan)
            if len(need):
                pm[need] = self._predict(k, [w[x][2] for x in need], 1)
            for (i, o, _), p, m in zip(w, q, pm):
                trail = self.traces.setdefault((i, o), [])
                if p < P["low"]:
                    trail.append([float(p), None, None, "clear"])
                    continue
                top = float(np.delete(m, self.ben).max())
                sample = [float(p), float(m[self.ben]), top]
                if p < (P["atk1"] if k == 1 else P["atkk"]):
                    if m[self.ben] >= SAFE:
                        trail.append(sample + ["clear"])
                        continue
                    if top < P["strong"]:
                        trail.append(sample + ["extend"])
                        still.append((i, o))
                        continue
                trail.append(sample + ["hit"])
                if not p <= self.best[i, s]:  # 같은 초에 여러 단계가 걸리면 확률이 가장 높은 것
                    self.best[i, s], self.stage[i, s], self.E[i, s] = p, k, m
                hot.add(i)
        self.pending = [x for x in still if s - x[1] + 1 < MAXLEN]
        self.held += [x for x in still if s - x[1] + 1 == MAXLEN]
        self._alerts(sorted(hot), s)
        self._watch(s)
        self.t, self.ms = s + 1, (time.perf_counter() - clock) * 1000

    def _alerts(self, hot: list[int], s: int) -> None:
        new = []
        for i in hot:
            a = self.own[i, s]
            if a >= 0 and self.attacks[a]["det"] < 0:
                self.attacks[a]["det"] = s
            p = self.best[[i], :s + 1]
            for x in build_incidents(p, self.E[[i], :s + 1], [self.devs[i]], self.F.classes, 0, 0, trig=np.isfinite(p)):
                if x["end"] != s:
                    continue
                key = (i, x["start"])
                if key not in self.inc_id:
                    self.inc_id[key] = len(self.incidents)
                    self.incidents.append({"d": i, "ring": None, "g": None, "stage": int(self.stage[i, x["start"]])})
                inc = self.incidents[self.inc_id[key]]
                inc.update(h=x["_history"], rep=int(x["repeat"]), real=bool((self.own[i, x["_times"]] >= 0).any()))
                if inc["ring"] is None and x["ring_at"] is not None:
                    inc["ring"] = x["ring_at"]
                    new.append({"time": x["ring_at"], "device": self.devs[i], "zone": DEVICES[self.devs[i]][0], "type": x["ring_type"], "_inc": inc})
        if new:
            self.rings += sorted(new, key=lambda r: -device_importance(r["device"]))
            g, _ = group_sounds(self.rings)  # 과거 정보만 쓰므로 앞의 결과는 바뀌지 않는다
            for j, x in enumerate(g):
                for n in x["_ids"]:
                    self.rings[n]["_inc"]["g"] = j
            self.sounds = [{"t": x["time"], "zone": x["zone"], "type": x["type"], "why": x["reason"],
                            "first": self.devs.index(x["first_device"])} for x in g]

    def _watch(self, s: int) -> None:
        """10초까지 의심으로 남은 것 중 앞뒤 10초에 경보가 없는 것만 관찰 목록에 올린다."""
        for i, o in [x for x in self.held if x[1] + QUIET <= s]:
            if np.isfinite(self.best[i, max(o - QUIET, 0):o + QUIET + 1]).any():
                continue
            real = bool((self.own[i, o:o + QUIET] >= 0).any())
            if i in self.last_caution and o - self.last_caution[i]["_o"] <= QUIET:
                self.last_caution[i].update(_o=o, real=self.last_caution[i]["real"] or real)
            else:
                self.last_caution[i] = {"d": i, "s": o, "t": s, "real": real, "_o": o}
                self.caution.append(self.last_caution[i])
        self.held = [x for x in self.held if x[1] + QUIET > s]
