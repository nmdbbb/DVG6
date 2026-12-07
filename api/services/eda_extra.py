"""Date-scoped versions of notebook A2–A8 and report anomaly scoring."""

import re
from collections import Counter
from itertools import combinations

import numpy as np
from minisom import MiniSom
from scipy.cluster.hierarchy import dendrogram, linkage
from scipy.spatial.distance import cdist, pdist
from scipy.stats import chi2_contingency

from api.schemas.eda_extra import (
    EdaMap,
    EdaMetricColumn,
    ExtraAnalysis,
    LineTree,
    MetricRow,
    MetricTable,
    ScoreHistogram,
)
from api.services.eda import MFR, PERIODS, Cohorts

KNOWN_AGE = "age_group <> 'UNKNOWN' and age_group is not null"
KNOWN_SEX = "sex in ('F', 'M')"
REPORTS = EdaMetricColumn(label="Số báo cáo", unit="count")
SHARE = EdaMetricColumn(label="Tỷ trọng", unit="percent")


def pct(n: int | float, total: int) -> float | None:
    return 100 * n / total if total else None


def rows_by_period(rows: list[dict], *keys: str) -> dict:
    return {tuple(row[k] for k in ("period", *keys)): row for row in rows}


def age_order(age: str) -> int:
    number = re.search(r"\d+", age)
    return int(number.group()) if number else 999


def known_age(c: Cohorts, terms: list[str], split_sex: bool) -> tuple[dict, dict]:
    sex = ", sex" if split_sex else ""
    known = f"{KNOWN_AGE} and {KNOWN_SEX}" if split_sex else KNOWN_AGE
    groups = c.query(
        f"select period, age_group {sex}, count(*) as n from cohort where {known} group by period, age_group {sex}"
    )
    counts = c.query(
        f"""
        , known as (select period, report_key, age_group {sex} from cohort where {known})
        select k.period, k.age_group {', k.sex' if split_sex else ''}, s.symptom,
               count(distinct k.report_key) as n
        from known k join analytics.mart_report_symptom s using (report_key)
        where s.symptom = any(:terms)
        group by k.period, k.age_group {', k.sex' if split_sex else ''}, s.symptom
    """,
        {"terms": terms},
    )
    dimensions = ["age_group", "sex"] if split_sex else ["age_group"]
    return rows_by_period(groups, *dimensions), rows_by_period(counts, *dimensions, "symptom")


def age_sex(c: Cohorts, out: ExtraAnalysis) -> None:
    out.features = c.terms()
    groups, counts = known_age(c, out.features, split_sex=True)
    ages = sorted({age for _, age, _ in groups}, key=age_order)
    for sex, name in (("F", "Nữ"), ("M", "Nam")):
        rows = []
        for age in ages:
            for term in out.features:
                values = []
                for period in PERIODS:
                    total = groups.get((period, age, sex), {}).get("n", 0)
                    n = counts.get((period, age, sex, term), {}).get("n", 0)
                    values.append([pct(n, total), n, total] if total else None)
                if any(v is not None for v in values):
                    rows.append(
                        MetricRow(labels=[age, term], current=values[0], previous=values[1])
                    )
        out.tables.append(
            MetricTable(
                title=f"Triệu chứng theo nhóm tuổi · {name}",
                headers=["Nhóm tuổi", "Triệu chứng"],
                columns=[
                    SHARE,
                    REPORTS,
                    EdaMetricColumn(label="Tổng báo cáo của nhóm", unit="count"),
                ],
                rows=rows,
                heat=True,
            )
        )
    out.notes.append(
        "Mẫu số là tất cả báo cáo của từng nhóm tuổi và giới đã biết. Cùng danh sách triệu chứng được dùng cho hai kỳ."
    )


def profile_sql() -> str:
    return """
        , selected_profiles as materialized (
            select s.report_key, array_agg(distinct s.symptom order by s.symptom) as profile
            from analytics.mart_report_symptom s join cohort c using (report_key)
            where s.symptom = any(:terms) group by s.report_key
        )
    """


def independence(c: Cohorts, out: ExtraAnalysis) -> None:
    out.features = c.terms(include_pair=True)
    members, params = c.vaccine_members("manufacturer")
    rows = c.query(
        profile_sql()
        + f"""
        , brand_members as ({members}), brand as (
            select report_key, case when count(*) > 1 then 'MULTIPLE' else min(bucket) end as maker
            from brand_members group by 1
        ), profiles as (
            select c.period, c.age_group, c.sex, c.report_year, coalesce(b.maker, 'UNKNOWN') as maker,
                   coalesce(s.profile, array[]::text[]) as profile
            from cohort c left join brand b using (report_key)
            left join selected_profiles s using (report_key)
        )
        select period, profile, d.dimension, d.bucket, count(*) as n
        from profiles p cross join lateral (values
            ('manufacturer', p.maker),
            ('report_year', p.report_year::text),
            ('age_group', nullif(p.age_group, 'UNKNOWN')),
            ('sex', case when p.sex in ('F','M') then p.sex end)
        ) d(dimension,bucket)
        where d.bucket is not null group by 1,2,3,4
    """,
        {**params, "terms": out.features},
    )
    profile_totals: Counter = Counter()
    buckets: dict[tuple, Counter] = {}
    for row in rows:
        if row["dimension"] == "manufacturer":
            profile_totals[(row["period"], tuple(row["profile"]))] += row["n"]
    kept = {key for (_, key), n in profile_totals.items() if n >= 5}
    for row in rows:
        key = tuple(row["profile"])
        profile = key if key in kept else None
        counts = buckets.setdefault((row["period"], row["dimension"]), Counter())
        counts[(row["bucket"], profile)] += row["n"]

    def measures(counts: Counter) -> list:
        groups = list(dict.fromkeys(group for group, _ in counts))
        profiles = list(dict.fromkeys(profile for _, profile in counts))
        n = sum(counts.values())
        if min(len(groups), len(profiles)) < 2:
            return [None, None, None, None, None, n]
        observed = [[counts[group, profile] for profile in profiles] for group in groups]
        test = chi2_contingency(observed, correction=False)
        v = np.sqrt(test.statistic / (n * (min(len(groups), len(profiles)) - 1)))
        return [
            float(v),
            float(test.statistic),
            int(test.dof),
            min(float(test.pvalue) * 4, 1.0),
            int((test.expected_freq < 5).sum()),
            n,
        ]

    labels = {
        "manufacturer": "Hãng vắc xin",
        "report_year": "Năm nhận báo cáo",
        "age_group": "Nhóm tuổi",
        "sex": "Giới tính",
    }
    out.tables.append(
        MetricTable(
            title="Liên hệ với hồ sơ triệu chứng",
            headers=["Biến phân nhóm"],
            columns=[
                EdaMetricColumn(label="Cramér’s V"),
                EdaMetricColumn(label="Chi-square", compare=False),
                EdaMetricColumn(label="Bậc tự do", unit="count", compare=False),
                EdaMetricColumn(label="p hiệu chỉnh Bonferroni", unit="probability", compare=False),
                EdaMetricColumn(label="Ô kỳ vọng dưới 5", unit="count", compare=False),
                REPORTS,
            ],
            rows=[
                MetricRow(
                    labels=[label],
                    current=measures(buckets.get(("current", key), Counter())),
                    previous=measures(buckets.get(("previous", key), Counter())),
                )
                for key, label in labels.items()
            ],
        )
    )
    out.notes.append(
        "Các hồ sơ xuất hiện dưới 5 lần ở cả hai kỳ được gộp. Dấu — ở Cramér’s V nghĩa là thiếu độ biến thiên, ví dụ kho chỉ có một năm. Chênh lệch V là mô tả. Ô có tần suất kỳ vọng thấp làm cho p kém tin cậy."
    )


def clusters(c: Cohorts, out: ExtraAnalysis) -> None:
    out.features = c.terms(include_pair=True)
    groups, counts = known_age(c, out.features, split_sex=False)
    ages = sorted({age for _, age in groups}, key=age_order)
    totals = {}
    for period in PERIODS:
        profiles = np.array(
            [
                [counts.get((period, age, term), {}).get("n", 0) for age in ages]
                for term in out.features
            ],
            dtype=float,
        )
        names = []
        vectors = []
        for term, values in zip(out.features, profiles, strict=True):
            totals[(period, term)] = int(values.sum())
            if values.sum():
                names.append(term)
                vectors.append(values / values.sum())
        if len(vectors) >= 2:
            tree = dendrogram(
                linkage(pdist(vectors, metric="cosine"), method="average"),
                labels=names,
                no_plot=True,
            )
            out.trees[period] = LineTree(
                labels=tree["ivl"],
                lines=[
                    list(zip(ys, xs, strict=True))
                    for xs, ys in zip(tree["icoord"], tree["dcoord"], strict=True)
                ],
            )
    rows = []
    for term in out.features:
        for age in ages:
            values = []
            for period in PERIODS:
                n = counts.get((period, age, term), {}).get("n", 0)
                total = totals[(period, term)]
                values.append([pct(n, total), n, total] if total else None)
            rows.append(MetricRow(labels=[term, age], current=values[0], previous=values[1]))
    out.tables.append(
        MetricTable(
            title="Cơ cấu tuổi của mỗi triệu chứng",
            headers=["Triệu chứng", "Nhóm tuổi"],
            columns=[
                SHARE,
                REPORTS,
                EdaMetricColumn(label="Báo cáo có tuổi đã biết", unit="count"),
            ],
            rows=rows,
            heat=True,
        )
    )
    out.notes.append(
        "Cây phân cụm dùng khoảng cách cosine và liên kết trung bình trên tỷ trọng từng nhóm tuổi. Hai cây được tính riêng trên cùng bộ triệu chứng và nhóm tuổi. Bảng bên dưới đối chiếu tỷ trọng của từng hồ sơ tuổi."
    )


def association_rules(c: Cohorts, out: ExtraAnalysis) -> None:
    out.features = c.terms(include_pair=True)
    histograms = c.query(
        profile_sql()
        + """
        select c.period, p.profile, count(*) as n
        from cohort c join selected_profiles p using (report_key)
        group by 1,2
    """,
        {"terms": out.features},
    )
    itemsets = {period: Counter() for period in PERIODS}
    for row in histograms:
        for size in range(1, min(3, len(row["profile"])) + 1):
            for items in combinations(row["profile"], size):
                itemsets[row["period"]][items] += row["n"]

    def rule_values(
        items: tuple[str, ...], lhs: tuple[str, ...], rhs: tuple[str, ...], period: str
    ) -> list:
        counts = itemsets[period]
        n, a, b, total = counts[items], counts[lhs], counts[rhs], c.totals[period]
        return [pct(n, total), pct(n, a), (n * total / (a * b)) if a and b else None, n, total]

    def frequent(v: list) -> bool:
        return v[0] is not None and v[0] >= 1 and v[1] is not None and v[1] >= 50 and v[2] > 1

    rows = []
    pool = itemsets["current"].keys() | itemsets["previous"].keys()
    for items in sorted(pool):
        if len(items) < 2 or (c.f.symptom and c.f.symptom not in items):
            continue
        for size in range(1, len(items)):
            for lhs in combinations(items, size):
                rhs = tuple(t for t in items if t not in lhs)
                now, before = (rule_values(items, lhs, rhs, period) for period in PERIODS)
                if frequent(now) or frequent(before):
                    rows.append(
                        MetricRow(
                            labels=[" + ".join(lhs), " + ".join(rhs)],
                            current=now,
                            previous=before,
                            current_visible=frequent(now),
                        )
                    )
    rows.sort(key=lambda row: max(row.current[2] or 0, row.previous[2] or 0), reverse=True)
    out.tables.append(
        MetricTable(
            title="Luật kết hợp triệu chứng",
            headers=["Vế điều kiện", "Vế kết quả"],
            columns=[
                EdaMetricColumn(label="Support", unit="percent"),
                EdaMetricColumn(label="Confidence", unit="percent"),
                EdaMetricColumn(label="Lift"),
                REPORTS,
                EdaMetricColumn(label="Tổng báo cáo", unit="count"),
            ],
            rows=rows,
        )
    )
    out.notes.append(
        "Gồm luật đạt support ≥ 1%, confidence ≥ 50% và lift > 1 ở ít nhất một kỳ. Tối đa 3 triệu chứng trong một luật. Bộ thứ tự hai vế được giữ khi đối chiếu."
    )


def allergen_links(c: Cohorts, out: ExtraAnalysis) -> None:
    out.features = c.terms()
    members, params = c.vaccine_members("manufacturer")
    for dimension, label, membership, args in (
        (
            "allergen",
            "Dị ứng được nêu trong báo cáo",
            """select c.period, a.report_key, a.allergen as bucket from cohort c
            join analytics.mart_report_allergen a using (report_key)""",
            {},
        ),
        (
            "manufacturer",
            "Hãng vắc xin",
            f"select * from ({members}) m where m.bucket = any(:makers)",
            {**params, "makers": list(MFR)},
        ),
    ):
        records = c.query(
            f"""
            , membership as materialized ({membership}), totals as (
                select period, bucket, count(distinct report_key) as total from membership group by 1,2
            ), edges as (
                select m.period, m.bucket, s.symptom, count(distinct m.report_key) as n
                from membership m join analytics.mart_report_symptom s using (report_key)
                where s.symptom = any(:terms) group by 1,2,3
            ), kept as (
                select distinct bucket,symptom from edges where n >= 50
            )
            select t.period, k.bucket, k.symptom, t.total, coalesce(e.n, 0) as n
            from kept k join totals t using (bucket)
            left join edges e using (period,bucket,symptom)
        """,
            {**args, "terms": out.features},
        )
        index = rows_by_period(records, "bucket", "symptom")
        rows = []
        for bucket, term in sorted({(r["bucket"], r["symptom"]) for r in records}):
            values = []
            for period in PERIODS:
                row = index.get((period, bucket, term))
                values.append(
                    [row["n"], pct(row["n"], row["total"]), row["total"]] if row else None
                )
            rows.append(
                MetricRow(
                    labels=[bucket, term],
                    current=values[0],
                    previous=values[1],
                    current_visible=bool(values[0] and values[0][0] >= 50),
                )
            )
        rows.sort(key=lambda r: max((r.current or [0])[0], (r.previous or [0])[0]), reverse=True)
        out.tables.append(
            MetricTable(
                title=label,
                headers=["Dị nguyên" if dimension == "allergen" else "Hãng", "Triệu chứng"],
                columns=[
                    REPORTS,
                    SHARE,
                    EdaMetricColumn(label="Tổng báo cáo của nhóm", unit="count"),
                ],
                rows=rows,
            )
        )
    out.notes.append(
        "Giữ liên kết có ít nhất 50 báo cáo ở một trong hai kỳ. Nhóm dị ứng chỉ dùng các tên đã ánh xạ chính xác hoặc gần đúng. Mỗi nhóm dùng tổng số báo cáo của chính nhóm đó làm mẫu số."
    )


def age_boxes(c: Cohorts, out: ExtraAnalysis) -> None:
    if c.f.symptom:
        out.features = [c.f.symptom]
    else:
        selected = c.query(
            """
            select s.symptom from cohort c join analytics.mart_report_symptom s using (report_key)
            where c.period = 'current' and c.age_yrs between 0 and 120
            group by 1 order by count(distinct c.report_key) desc, 1 limit 10
        """
        )
        out.features = [row["symptom"] for row in selected]
    records = c.query(
        """
        , ages as materialized (
            select distinct c.period, c.report_key, s.symptom, c.age_yrs as age
            from cohort c join analytics.mart_report_symptom s using (report_key)
            where c.age_yrs between 0 and 120 and s.symptom = any(:terms)
        ), summary as (
            select period, symptom, count(*) as n, min(age) as low, max(age) as high,
                   percentile_cont(array[0.25, 0.5, 0.75]) within group(order by age) as qs
            from ages group by period,symptom
        )
        select s.*,
            min(a.age) filter (where a.age >= s.qs[1] - 1.5 * (s.qs[3] - s.qs[1])) as lower,
            max(a.age) filter (where a.age <= s.qs[3] + 1.5 * (s.qs[3] - s.qs[1])) as upper
        from summary s join ages a using (period,symptom) group by s.period,s.symptom,s.n,s.low,s.high,s.qs
    """,
        {"terms": out.features},
    )
    index = rows_by_period(records, "symptom")
    rows = []
    for term in out.features:
        values = []
        for period in PERIODS:
            row = index.get((period, term))
            values.append(
                [row["n"], row["lower"], *row["qs"], row["upper"], row["low"], row["high"]]
                if row
                else None
            )
        rows.append(MetricRow(labels=[term], current=values[0], previous=values[1]))
    out.tables.append(
        MetricTable(
            title="Phân bố tuổi theo triệu chứng",
            headers=["Triệu chứng"],
            columns=[
                REPORTS,
                *[
                    EdaMetricColumn(label=label, unit="years")
                    for label in (
                        "Râu dưới",
                        "Q1",
                        "Trung vị",
                        "Q3",
                        "Râu trên",
                        "Nhỏ nhất",
                        "Lớn nhất",
                    )
                ],
            ],
            rows=rows,
        )
    )
    out.notes.append(
        "Chỉ dùng tuổi từ 0 đến 120. Hộp biểu diễn Q1–Q3, vạch giữa là trung vị, hai râu theo 1,5 lần khoảng tứ phân vị. Một báo cáo có thể đóng góp cho nhiều triệu chứng."
    )


def sample(c: Cohorts, terms: list[str], size: int) -> dict:
    rows = c.query(
        """
        , sample as (
            select period,report_key,row_number() over (partition by period order by md5(report_key::text)) as ord
            from cohort
        ), selected as (select period,report_key,ord from sample where ord <= :size)
        select r.period,r.report_key, array_remove(array_agg(distinct s.symptom order by s.symptom), null) as profile
        from selected r left join analytics.mart_report_symptom s
            on s.report_key = r.report_key and s.symptom = any(:terms)
        group by r.period,r.report_key,r.ord order by r.period,r.ord
    """,
        {"size": size, "terms": terms},
    )
    samples = {}
    for period in PERIODS:
        subset = [r for r in rows if r["period"] == period]
        ids = [r["report_key"] for r in subset]
        matrix = np.zeros((len(subset), len(terms)), dtype=np.uint8)
        features = {term: j for j, term in enumerate(terms)}
        for i, row in enumerate(subset):
            matrix[i, [features[t] for t in row["profile"]]] = 1
        samples[period] = ids, matrix
    return samples


def som_map(c: Cohorts, out: ExtraAnalysis) -> None:
    out.features = c.terms(include_pair=True)
    samples = sample(c, out.features, 10_000)
    # The notebook's inner join discards profiles with no selected symptom.
    data = {p: x[x.any(axis=1)].astype(float) for p, (_, x) in samples.items()}
    reference = data["previous"] if len(data["previous"]) >= 2 else data["current"]
    out.notes.append(
        "Mỗi kỳ lấy tối đa 10.000 báo cáo theo cùng cách lấy mẫu cố định, sau đó giữ báo cáo có ít nhất một triệu chứng thuộc bộ đặc trưng. SOM lục giác 15 × 15 được huấn luyện một lần trên kỳ trước khi đủ mẫu. Hai kỳ dùng chung bản đồ để so sánh tỷ trọng theo từng ô."
    )
    if min(len(reference), len(out.features)) < 2:
        out.notes.append("Chưa đủ hồ sơ hoặc triệu chứng để huấn luyện bản đồ SOM.")
        return
    lane = 15
    som = MiniSom(
        lane,
        lane,
        len(out.features),
        sigma=2,
        learning_rate=0.5,
        topology="hexagonal",
        random_seed=42,
    )
    som.random_weights_init(reference)
    som.train_random(reference, num_iteration=min(20_000, max(2_000, len(reference) * 2)))
    weights = som.get_weights().reshape(lane * lane, -1)
    hits = {}
    metrics = {}
    for period, x in data.items():
        if not len(x):
            continue
        distances = cdist(x, weights, metric="euclidean")
        winner = distances.argmin(axis=1)
        counts = np.bincount(winner, minlength=lane * lane)
        hits[period] = (counts * (100 / len(x))).tolist()
        metrics[period] = [
            len(x),
            len(out.features),
            int(np.count_nonzero(counts)),
            float(distances[np.arange(len(x)), winner].mean()),
        ]
    if "current" in hits:
        out.maps.append(
            EdaMap(
                name="Tỷ trọng báo cáo theo ô SOM",
                width=lane,
                height=lane,
                current=hits["current"],
                previous=hits.get("previous"),
                unit="percent",
            )
        )
    out.maps.append(
        EdaMap(
            name="U-Matrix · khoảng cách giữa ô lân cận",
            width=lane,
            height=lane,
            current=som.distance_map().ravel().tolist(),
        )
    )
    for j, feature in enumerate(out.features):
        out.maps.append(
            EdaMap(name=feature, width=lane, height=lane, current=weights[:, j].tolist())
        )
    if reference is data["current"]:
        out.notes.append(
            "Mô hình dùng kỳ đang xem làm tập tham chiếu vì kỳ trước thiếu mẫu. Web không suy ra thay đổi giữa kỳ khi không có đủ mẫu đối chiếu."
        )
        if out.maps[0].unit == "percent":
            out.maps[0].previous = None
    out.tables.append(
        MetricTable(
            title="Mẫu và độ khớp bản đồ",
            headers=["Phép đo"],
            columns=[
                REPORTS,
                EdaMetricColumn(label="Số triệu chứng", unit="count"),
                EdaMetricColumn(label="Số ô có báo cáo", unit="count"),
                EdaMetricColumn(label="Sai số lượng tử hóa trung bình"),
            ],
            rows=[
                MetricRow(
                    labels=["Bản đồ 15 × 15"],
                    current=metrics.get("current"),
                    previous=metrics.get("previous"),
                )
            ],
        )
    )


def noise_features(c: Cohorts, reference_period: str) -> list[str]:
    rows = c.query(
        """
        select s.symptom
        from analytics.mart_report_symptom s join cohort c using (report_key)
        where c.period = :reference_period group by s.symptom
        having count(distinct c.report_key) >= :minimum
        order by count(distinct c.report_key) desc, s.symptom limit 100
    """,
        {"reference_period": reference_period, "minimum": 0.005 * c.totals[reference_period]},
    )
    return [row["symptom"] for row in rows]


def anomaly_scores(x: np.ndarray, ref: np.ndarray, *, same_sample: bool) -> tuple:
    actual_k = min(10, len(ref) - 1)
    knn = []
    for start in range(0, len(x), 128):
        block = x[start : start + 128]
        distances = cdist(block, ref, metric="hamming")
        if same_sample:
            distances[np.arange(len(block)), start + np.arange(len(block))] = np.inf
        knn.extend(
            np.partition(distances, actual_k - 1, axis=1)[:, :actual_k].mean(axis=1).tolist()
        )

    refs = ref.astype(np.int32)
    counts = refs.T @ refs
    patterns = []
    rare = []
    for row in x:
        ix = np.flatnonzero(row)
        if not len(ix):
            rare.append(0.0)
            patterns.append(())
            continue
        if len(ix) == 1:
            left = right = ix
        else:
            a, b = np.triu_indices(len(ix), 1)
            left, right = ix[a], ix[b]
        supports = counts[left, right] - int(same_sample)
        surprise = -np.log((supports + 1) / (len(ref) + 1 - int(same_sample)))
        j = int(surprise.argmax())
        patterns.append((left[j], right[j]) if left[j] != right[j] else (left[j],))
        rare.append(float(surprise.mean()))
    return np.array(knn), np.array(rare), patterns


def noise(c: Cohorts, out: ExtraAnalysis) -> None:
    ref_period = "previous" if c.totals["previous"] >= 2 else "current"
    out.features = noise_features(c, ref_period)
    out.notes.append(
        "Mỗi kỳ chấm tối đa 5.000 báo cáo bằng khoảng cách Hamming đến 10 hàng xóm gần nhất và điểm độ hiếm của cặp triệu chứng. Danh sách triệu chứng đạt tỷ trọng từ 0,5%, tập hàng xóm và ngưỡng phân vị 99 lấy từ cùng kỳ tham chiếu. Khi chấm chính kỳ đó, báo cáo đang xét được bỏ ra khỏi mẫu tham chiếu."
    )
    if not out.features or c.totals[ref_period] < 2:
        out.notes.append("Chưa đủ báo cáo hoặc triệu chứng để tính điểm bất thường.")
        return
    if ref_period == "current":
        out.notes.append(
            "Kỳ đang xem được dùng làm tham chiếu vì kỳ trước thiếu mẫu. Chỉ hiển thị điểm của kỳ đang xem."
        )
    samples = sample(c, out.features, 5_000)
    ref = samples[ref_period][1]
    scores = {
        p: anomaly_scores(x, ref, same_sample=(p == ref_period))
        for p, (_, x) in samples.items()
        if len(x) and (p == "current" or ref_period == "previous")
    }
    thresholds = [float(np.quantile(values, 0.99)) for values in scores[ref_period][:2]]
    metric_columns = [
        EdaMetricColumn(label="Số báo cáo được chấm", unit="count"),
        EdaMetricColumn(label="Điểm trung vị"),
        EdaMetricColumn(label="Ngưỡng phân vị 99", compare=False),
        EdaMetricColumn(label="Số báo cáo đạt ngưỡng và có điểm dương", unit="count"),
        SHARE,
    ]
    metrics = []
    names = ["Khoảng cách Hamming k-NN", "Độ hiếm của tổ hợp triệu chứng"]

    def values(period: str, metric: int) -> list | None:
        if period not in scores:
            return None
        s = scores[period][metric]
        threshold = thresholds[metric]
        flagged = int(((s >= threshold) & (s > 0)).sum())
        return [len(s), float(np.median(s)), threshold, flagged, pct(flagged, len(s))]

    for j, name in enumerate(names):
        metrics.append(
            MetricRow(labels=[name], current=values("current", j), previous=values("previous", j))
        )
        max_score = max(float(record[j].max()) for record in scores.values())
        bounds = np.linspace(0, max_score or 1, 11)
        bins = [f"{a:.2f}–{b:.2f}" for a, b in zip(bounds[:-1], bounds[1:], strict=True)]
        hist = {p: np.histogram(record[j], bins=bounds)[0].tolist() for p, record in scores.items()}
        out.histograms.append(
            ScoreHistogram(
                title=name,
                bins=bins,
                current=hist.get("current", []),
                previous=hist.get("previous"),
            )
        )
    out.tables.append(
        MetricTable(
            title="Điểm trên mẫu báo cáo",
            headers=["Cách chấm"],
            columns=metric_columns,
            rows=metrics,
        )
    )
    if "current" in scores:
        distance, rarity, patterns = scores["current"]
        ids, x = samples["current"]
        chosen = set(np.argsort(-distance, kind="stable")[:10]) | set(
            np.argsort(-rarity, kind="stable")[:10]
        )
        rows = [
            MetricRow(
                labels=[
                    str(ids[i]),
                    " + ".join(out.features[j] for j in patterns[i])
                    or "Chưa có triệu chứng trong bộ đặc trưng",
                ],
                current=[int(x[i].sum()), float(distance[i]), float(rarity[i])],
                report_key=ids[i],
            )
            for i in sorted(chosen, key=lambda i: (-distance[i], -rarity[i], i))
        ]
        out.tables.append(
            MetricTable(
                title="Báo cáo có điểm cao trong mẫu kỳ đang xem",
                headers=["Mã VAERS", "Tổ hợp hiếm nhất"],
                columns=[
                    EdaMetricColumn(label="Số triệu chứng thuộc bộ đặc trưng", unit="count"),
                    EdaMetricColumn(label="Điểm Hamming"),
                    EdaMetricColumn(label="Điểm độ hiếm"),
                ],
                rows=rows,
                comparison=False,
            )
        )
    out.notes.append(
        "Điểm cao dùng để ưu tiên đọc lại. Ngưỡng thử nghiệm có thể giữ nhiều báo cáo đồng điểm. Kết quả không tự gán nhãn hay loại báo cáo."
    )


ANALYSES = {
    "A2": age_sex,
    "A3": independence,
    "A4": clusters,
    "A5": association_rules,
    "A6": som_map,
    "A7": allergen_links,
    "A8": age_boxes,
    "noise": noise,
}
