"""
Расчёт таможни по формулам из ТЗ (без библиотеки TKS).
"""
from __future__ import annotations

from typing import Final

from core.customs_formulas import excise_rate_for_hp, get_customs_formulas
from domain.customs_ru import (
    calculate_customs_fees,
    calculate_duty_legal,
    calculate_ets_duty_physical,
    calculate_recycling_fee,
)
from domain.interfaces import ICurrencyProvider, ICustomsCalculator
from domain.models import CalcInputDTO, CustomsResultDTO


class RussianCustomsCalculator(ICustomsCalculator):
    """
    Таможенные платежи в разбивке как у tks.ru (СТП): сборы, пошлина, акциз, НДС, утильсбор.
    Пошлина: физлицо — ЕТС (Решение ЕЭК №107), юрлицо — ЕТТ; акциз и НДС — по СТП для обоих.
    """

    # Категории возраста под таблицы ЕЭК (u3 = до 3 лет, 3to5, 5to7, o7 = старше 7)
    _AGE_TO_CATEGORY: Final[dict[str, str]] = {
        "Меньше 3-х лет": "u3",
        "3–5 лет": "3to5",
        "5–7 лет": "5to7",
        "Больше 7 лет": "o7",
    }

    _TRANSPORT: Final[dict[str, str]] = {
        "Легковой": "passenger",
        "Мотоцикл": "motorcycle",
        "Пикап": "pickup",
    }

    _CLIENT: Final[dict[str, str]] = {
        "физ. лицо": "physical",
        "юр. лицо": "legal",
    }

    _ENGINE: Final[dict[str, str]] = {
        "Бензин": "petrol",
        "Дизель": "diesel",
        "Электро": "electric",
        "Гибрид параллельный": "hybrid_parallel",
        "Гибрид последовательный": "hybrid_series",
    }

    def __init__(self, currency_provider: ICurrencyProvider):
        self._currency = currency_provider

    @staticmethod
    def _map(mapping: dict[str, str], value: str, field: str) -> str:
        out = mapping.get(value)
        if not out:
            raise ValueError(f"Некорректное значение «{field}»: {value!r}")
        return out

    @staticmethod
    def _excise_and_nds(
        taxable_rub: float,
        duty: float,
        power_hp: int,
        *,
        vehicle_type: str,
        engine_type: str,
        client_type: str,
    ) -> tuple[float, float]:
        """
        Акциз:
          1) все электро авто и электро мотоциклы,
          2) все мотоциклы,
          3) все авто при юр. лице.
        НДС: для любого транспорта только при юр. лице.
        """
        is_auto = vehicle_type in ("passenger", "pickup")
        is_motorcycle = vehicle_type == "motorcycle"
        is_electric = engine_type == "electric"
        is_legal = client_type == "legal"

        apply_excise = is_motorcycle or (is_electric and is_auto) or (is_auto and is_legal)
        rate = excise_rate_for_hp(power_hp) if apply_excise else 0.0
        excise_rub = round(float(power_hp) * rate, 2) if apply_excise else 0.0

        nds_rub = 0.0
        if is_legal:
            nds_base = taxable_rub + duty + excise_rub
            nds_rub = round(nds_base * get_customs_formulas().nds_rate, 2)
        return excise_rub, nds_rub

    async def calculate(self, data: CalcInputDTO) -> CustomsResultDTO:
        age_raw = (data.age or "").strip()
        age_code = self._AGE_TO_CATEGORY.get(age_raw) or {
            "больше 7 лет": "o7",
            ">7 лет": "o7",
            "старше 7 лет": "o7",
        }.get(age_raw.lower())
        if age_code is None:
            raise ValueError(f"Неизвестный возраст автомобиля: {data.age!r}")

        engine_type = self._map(self._ENGINE, data.engine_type, "тип двигателя")
        vehicle_type = self._map(self._TRANSPORT, data.transport_type, "тип ТС")
        client_type = self._map(self._CLIENT, data.client_type, "тип клиента")

        eur_rub = await self._currency.get_rate("EUR")
        taxable_rub = data.price_in_currency * await self._currency.get_rate(data.currency)

        customs_fee = calculate_customs_fees(taxable_rub)

        # -----------------------------
        # Формулы/подстановки (для UI)
        # -----------------------------
        cfg = get_customs_formulas()

        # Таможенные сборы (таблица по ТС ₽)
        chosen_fee = cfg.customs_fees.over_max_fee
        chosen_max = None
        for band in cfg.customs_fees.bands:
            if taxable_rub <= band.max_rub:
                chosen_fee = band.fee
                chosen_max = band.max_rub
                break
        if chosen_max is not None:
            customs_fee_formula = (
                f"Решение: сборы = {chosen_fee:.2f} ₽ при ТС <= {chosen_max:.2f} ₽; "
                f"подстановка: ТС={taxable_rub:.2f} ₽; результат={customs_fee:.2f} ₽"
            )
        else:
            customs_fee_formula = (
                f"Решение: сборы = {chosen_fee:.2f} ₽ при ТС > max; "
                f"подстановка: ТС={taxable_rub:.2f} ₽; результат={customs_fee:.2f} ₽"
            )

        if client_type == "physical":
            duty = calculate_ets_duty_physical(
                taxable_value_rub=taxable_rub,
                volume_cm3=data.volume_cm3 or 0,
                age_category=age_code,
                engine_type=engine_type,
                eur_rub=eur_rub,
            )
        else:
            duty = calculate_duty_legal(
                taxable_value_rub=taxable_rub,
                volume_cm3=data.volume_cm3 or 0,
                age_category=age_code,
                engine_type=engine_type,
                eur_rub=eur_rub,
                vehicle_type=vehicle_type,
            )

        # Пошлина (с подробной формулой)
        if client_type == "physical":
            vol = int(data.volume_cm3 or 0)
            value_eur = taxable_rub / eur_rub

            if engine_type == "electric":
                if age_code == "u3":
                    # В domain для electric vol сбрасывается в 0 => min-часть = 0
                    band = next((b for b in cfg.ets_physical_u3.bands if value_eur < b.max_eur), None)
                    pct = band.percent if band else cfg.ets_physical_u3.bands[-1].percent
                    duty_formula = (
                        f"Решение: для до 3 лет (u3) пошлина = max(ТС*({pct:.0f}%)/100, min)=ТС*{pct:.2f}%/100; "
                        f"подстановка: ТС={taxable_rub:.2f} ₽; результат={duty:.2f} ₽"
                    )
                else:
                    duty_fraction = cfg.ets_physical_electric.duty_percent_over_3_years
                    pct = duty_fraction * 100
                    duty_formula = (
                        f"Решение: для electric и age!=u3 пошлина = ТС*{pct:.2f}% (ТС*{duty_fraction:.4f}); "
                        f"подстановка: ТС={taxable_rub:.2f} ₽; результат={duty:.2f} ₽"
                    )
            else:
                if age_code == "u3":
                    band = next((b for b in cfg.ets_physical_u3.bands if value_eur < b.max_eur), None)
                    pct = (band.percent / 100.0) if band else (cfg.ets_physical_u3.bands[-1].percent / 100.0)
                    min_eur = band.min_eur_per_cm3 if band else cfg.ets_physical_u3.bands[-1].min_eur_per_cm3
                    from_pct = taxable_rub * pct
                    from_min = min_eur * vol * eur_rub
                    duty_formula = (
                        "Решение: пошлина = max(ТС*процент, мин_евро_за_см3*объём*EUR_курс). "
                        f"подстановка: ТС={taxable_rub:.2f} ₽, процент={pct*100:.2f}%, "
                        f"объём={vol} см³, EUR_курс={eur_rub:.4f} ₽. "
                        f"Считаем: ТС*{pct*100:.2f}%={from_pct:.2f} ₽; "
                        f"и {min_eur:.2f}*{vol}*{eur_rub:.4f}={from_min:.2f} ₽; результат={duty:.2f} ₽"
                    )
                else:
                    # age!=u3: пошлина = rate(€/см3 по объёму)*объём*EUR_курс
                    breakpoints = cfg.ets_physical_volume_cc_breakpoints
                    rates = (
                        cfg.ets_physical_over_3.three_to_five
                        if age_code == "3to5"
                        else cfg.ets_physical_over_3.over_seven
                    )
                    idx = 0
                    for i, bp in enumerate(breakpoints):
                        if vol <= bp:
                            idx = i
                            break
                    rate = rates[idx]
                    duty_formula = (
                        "Решение: пошлина = rate(€/см³ по объёму)*объём*EUR_курс. "
                        f"подстановка: объём={vol} см³, rate={rate:.2f} €/см³, EUR_курс={eur_rub:.4f} ₽. "
                        f"Считаем: {rate:.2f}*{vol}*{eur_rub:.4f}={duty:.2f} ₽"
                    )
        else:
            # Юрлица: либо отдельные правила для пикапов, либо таблицы YAML.
            vol = int(data.volume_cm3 or 0)
            if vehicle_type == "pickup" and age_code in ("3to5", "5to7", "o7"):
                if age_code == "3to5":
                    chosen_pct = 0.10 if vol <= 2500 else 0.15
                    chosen_eur = 0.0
                    from_pct = taxable_rub * chosen_pct
                    from_min = 0.0
                    duty_formula = (
                        "Решение: пикап (юрлицо) пошлина по таблице: "
                        "для 3–5 лет: <=2500 см³ → 10%, иначе 15%. "
                        f"подстановка: ТС={taxable_rub:.2f} ₽, объём={vol} см³, доля={chosen_pct*100:.2f}%. "
                        f"Считаем: {taxable_rub:.2f}*{chosen_pct:.4f}={from_pct:.2f} ₽; результат={duty:.2f} ₽"
                    )
                elif age_code == "5to7":
                    if vol <= 2500:
                        chosen_pct = 0.10
                        chosen_eur = 0.13
                    else:
                        chosen_pct = 0.15
                        chosen_eur = 0.0
                    from_pct = taxable_rub * chosen_pct
                    from_min = chosen_eur * vol * eur_rub
                    duty_formula = (
                        "Решение: пикап (юрлицо) пошлина по таблице: "
                        "для 5–7 лет: <=2500 см³ → max(10% от ТС, 0.13 €/см³*объём*курс), иначе 15%. "
                        f"подстановка: ТС={taxable_rub:.2f} ₽, объём={vol} см³, доля={chosen_pct*100:.2f}%, "
                        f"EUR_курс={eur_rub:.4f} ₽, min={chosen_eur:.2f} €/см³. "
                        f"Считаем: ТС*{chosen_pct:.4f}={from_pct:.2f} ₽; min={chosen_eur:.2f}*{vol}*{eur_rub:.4f}={from_min:.2f} ₽; "
                        f"результат={duty:.2f} ₽"
                    )
                else:  # o7
                    chosen_pct = 0.0
                    chosen_eur = 1.0
                    from_pct = 0.0
                    from_min = chosen_eur * vol * eur_rub
                    duty_formula = (
                        "Решение: пикап (юрлицо) пошлина по таблице: "
                        ">7 лет → 1 €/см³ * объём * курс. "
                        f"подстановка: объём={vol} см³, EUR_курс={eur_rub:.4f} ₽, rate={chosen_eur:.2f} €/см³. "
                        f"Считаем: {chosen_eur:.2f}*{vol}*{eur_rub:.4f}={from_min:.2f} ₽; результат={duty:.2f} ₽"
                    )
            else:
                # Общий случай: max(% от ТС, min €/см3 * объём * курс) по таблицам YAML
                et = "diesel" if engine_type == "diesel" else "petrol"
                rows = cfg.legal_duty[et][age_code]
                chosen_pct = None
                chosen_eur = None
                for r in rows:
                    lo, hi, pct, eur_cm3 = r
                    if lo <= vol <= hi:
                        chosen_pct, chosen_eur = float(pct), float(eur_cm3)
                        break
                if chosen_pct is None or chosen_eur is None:
                    lo, hi, pct, eur_cm3 = rows[-1]
                    chosen_pct, chosen_eur = float(pct), float(eur_cm3)
                from_pct = taxable_rub * chosen_pct
                from_min = chosen_eur * vol * eur_rub
                duty_formula = (
                    "Решение: для legal пошлина = max(ТС*доля, min_евро_за_см3*объём*EUR_курс). "
                    f"подстановка: ТС={taxable_rub:.2f} ₽, доля={chosen_pct*100:.2f}%, объём={vol} см³, "
                    f"EUR_курс={eur_rub:.4f} ₽, min={chosen_eur:.2f} €/см³. "
                    f"Считаем: ТС*{chosen_pct:.4f}={from_pct:.2f} ₽; {chosen_eur:.2f}*{vol}*{eur_rub:.4f}={from_min:.2f} ₽; "
                    f"результат={duty:.2f} ₽"
                )

        # СТП (совокупный таможенный платеж): акциз + НДС — и для физлица, как в калькуляторе tks.ru
        excise_rub, nds_rub = RussianCustomsCalculator._excise_and_nds(
            taxable_rub,
            duty,
            data.power_hp,
            vehicle_type=vehicle_type,
            engine_type=engine_type,
            client_type=client_type,
        )

        excise_rate = excise_rate_for_hp(data.power_hp)
        nds_rate = cfg.nds_rate
        is_auto = vehicle_type in ("passenger", "pickup")
        is_motorcycle = vehicle_type == "motorcycle"
        is_electric = engine_type == "electric"
        is_legal = client_type == "legal"
        apply_excise = is_motorcycle or (is_electric and is_auto) or (is_auto and is_legal)

        if apply_excise:
            excise_formula = (
                "Решение: акциз = мощность_лс * ставка_акциза. "
                f"подстановка: мощность={data.power_hp} л.с., ставка={excise_rate:.2f} ₽/л.с.; "
                f"Считаем: {data.power_hp}*{excise_rate:.2f}={excise_rub:.2f} ₽"
            )
        else:
            excise_formula = (
                "Решение: акциз не применяется по правилу: "
                "акциз считается только для электро авто/мото, всех мотоциклов, "
                "и всех авто при юр. лице."
            )

        if is_legal:
            nds_base = taxable_rub + duty + excise_rub
            nds_formula = (
                "Решение: НДС = (ТС + пошлина + акциз) * ставка_НДС (только для юр. лица). "
                f"подстановка: ТС={taxable_rub:.2f} ₽, пошлина={duty:.2f} ₽, акциз={excise_rub:.2f} ₽, ставка={nds_rate:.2f}. "
                f"Считаем: ({taxable_rub:.2f}+{duty:.2f}+{excise_rub:.2f})*{nds_rate:.2f}={nds_rub:.2f} ₽"
            )
        else:
            nds_formula = "Решение: НДС не применяется, т.к. ввозит физ. лицо."

        recycling_fee = calculate_recycling_fee(
            vehicle_type=vehicle_type,
            engine_volume_cc=data.volume_cm3 or 0,
            power_hp=data.power_hp,
            age_category=age_code,
            engine_type=engine_type,
            client_type=client_type,
        )

        clr = get_customs_formulas().clearance
        clearance_expenses = clr.fixed_rub + clr.percent_of_value * taxable_rub

        # Формула утильсбора (коэфф. или фикс)
        recycling_cfg = cfg.recycling
        is_new = age_code == "u3"
        hp = int(data.power_hp)
        recycling_fee_formula = ""
        # Формула утильсбора должна совпадать с domain/customs_ru.py (таблицы по bands).
        is_physical = client_type.lower() == "physical"
        vol = int(data.volume_cm3 or 0)
        is_ev_or_seq_hybrid = engine_type in ("electric", "hybrid_series")

        # ====================== ОТДЕЛЬНАЯ ЛОГИКА ДЛЯ ПИКАПОВ (юрлица) ======================
        if vehicle_type == "pickup" and not is_physical:
            pickup_cfg = recycling_cfg.pickup_legal
            coeff = pickup_cfg.u3_coeff if is_new else pickup_cfg.over3_coeff
            recycling_fee_formula = (
                "Решение: утильсбор (пикап юрлицо) = pickup_base_rub * coeff_age. "
                f"подстановка: base={pickup_cfg.base_rub:.2f} ₽; "
                f"возраст={'до 3 лет' if is_new else 'старше 3 лет'} => coeff={coeff:.4f}. "
                f"Считаем: {pickup_cfg.base_rub:.2f}*{coeff:.4f}={recycling_fee:.2f} ₽"
            )
        # =================================================================================================
        else:
            if is_ev_or_seq_hybrid:
                bands_key = "physical_ev_hybrid_bands" if is_physical else "legal_ev_hybrid_bands"
            else:
                if vol > 3000 and is_physical:
                    bands_key = "legal_ice_3to35_bands" if vol <= 3500 else "legal_ice_over35_bands"
                else:
                    if vol <= 2000:
                        bands_key = "physical_ice_1to2_bands" if is_physical else "legal_ice_1to2_bands"
                    elif vol <= 3000:
                        bands_key = "physical_ice_2to3_bands" if is_physical else "legal_ice_2to3_bands"
                    elif vol <= 3500:
                        bands_key = "legal_ice_3to35_bands"
                    else:
                        bands_key = "legal_ice_over35_bands"

            bands = getattr(recycling_cfg, bands_key)

            chosen_row = bands[-1]
            for row in bands:
                if hp <= row.max_hp:
                    chosen_row = row
                    break

            coeff_from_band = chosen_row.coeff_new if is_new else chosen_row.coeff_old
            multiplier = 1.0
            vm = recycling_cfg.vehicle_multipliers
            if vehicle_type == "motorcycle":
                multiplier *= vm.motorcycle_physical if is_physical else vm.motorcycle_legal

            total_coeff = coeff_from_band * multiplier
            recycling_fee_formula = (
                "Решение: утильсбор = base_rub * coeff_selected (по bands) * множители типа ТС. "
                f"подстановка: base={recycling_cfg.base_rub:.2f} ₽; bands={bands_key}; "
                f"мощность={hp} л.с. <= {chosen_row.max_hp} => coeff={coeff_from_band:.4f}; "
                f"множитель типа ТС={multiplier:.4f}. "
                f"Считаем: {recycling_cfg.base_rub:.2f}*{total_coeff:.4f}={recycling_fee:.2f} ₽"
            )

        clearance_formula = (
            "Решение: оформление = fixed + percent * ТС. "
            f"подстановка: fixed={clr.fixed_rub:.2f} ₽, percent={clr.percent_of_value:.6f}, ТС={taxable_rub:.2f} ₽. "
            f"Считаем: {clr.fixed_rub:.2f}+{clr.percent_of_value:.6f}*{taxable_rub:.2f}={clearance_expenses:.2f} ₽"
        )

        return CustomsResultDTO(
            customs_fee=customs_fee,
            duty=duty,
            recycling_fee=recycling_fee,
            clearance_expenses=clearance_expenses,
            excise=excise_rub,
            nds=nds_rub,
            customs_fee_formula=customs_fee_formula,
            duty_formula=duty_formula,
            excise_formula=excise_formula,
            nds_formula=nds_formula,
            recycling_fee_formula=recycling_fee_formula,
            clearance_expenses_formula=clearance_formula,
        )