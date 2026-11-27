from flask import Flask, jsonify, render_template, request

app = Flask(__name__)

# Baseline South African macro reference (SARB Repo 7.25%, Prime 10.75%, StatsSA CPI 5.2%)
BASELINE_MACRO = {
    "repo_rate_pct": 7.25,
    "prime_rate_pct": 10.75,
    "cpi_yoy_pct": 5.2,
    "usd_zar": 17.35,
}

# Sector sensitivity weights for 4-quarter simulation
SECTOR_PROFILES = {
    "retail_fmcg": {
        "label": "Retail & FMCG",
        "demand_rate_elasticity": -0.35,
        "fx_cost_passthrough": 0.30,
        "cpi_cost_passthrough": 0.55,
    },
    "mining_resources": {
        "label": "Mining & Resources",
        "demand_rate_elasticity": -0.05,
        "fx_cost_passthrough": -0.45,
        "cpi_cost_passthrough": 0.60,
    },
    "transport_logistics": {
        "label": "Transport & Logistics",
        "demand_rate_elasticity": -0.25,
        "fx_cost_passthrough": 0.40,
        "cpi_cost_passthrough": 0.75,
    },
    "manufacturing": {
        "label": "Manufacturing",
        "demand_rate_elasticity": -0.30,
        "fx_cost_passthrough": 0.45,
        "cpi_cost_passthrough": 0.65,
    },
}


def simulate_business(payload: dict) -> dict:
    sector_key = payload.get("sector", "retail_fmcg")
    profile = SECTOR_PROFILES.get(sector_key, SECTOR_PROFILES["retail_fmcg"])

    q_revenue = float(payload.get("quarterly_revenue", 1_500_000))
    base_op_margin_pct = float(payload.get("operating_margin_pct", 14.0))
    floating_debt = float(payload.get("floating_debt", 750_000))
    import_share_pct = float(payload.get("import_share_pct", 30.0)) / 100.0

    repo_shock_bps = float(payload.get("repo_shock_bps", 50.0))
    fx_shock_pct = float(payload.get("fx_shock_pct", 5.0))
    cpi_shock_pct_pts = float(payload.get("cpi_shock_pct_pts", 1.0))

    rate_change_pct = repo_shock_bps / 100.0
    effective_import_weight = max(
        0.0, min(1.0, 0.5 * import_share_pct + 0.5 * abs(profile["fx_cost_passthrough"]))
    )

    if profile["fx_cost_passthrough"] < 0:
        fx_net_rev_impact_pct = (-profile["fx_cost_passthrough"]) * fx_shock_pct * 0.5
        fx_cost_impact_pct = import_share_pct * fx_shock_pct * 0.4
    else:
        fx_net_rev_impact_pct = 0.0
        fx_cost_impact_pct = effective_import_weight * fx_shock_pct

    quarters = []
    cum_ebit_delta = 0.0
    cum_interest_delta = 0.0
    cum_net_cash_delta = 0.0

    for q in range(1, 5):
        pass_through = min(1.0, q * 0.35)

        rev_growth_shock = (
            profile["demand_rate_elasticity"] * rate_change_pct * pass_through
            + fx_net_rev_impact_pct * pass_through
        )
        sim_revenue = q_revenue * (1.0 + rev_growth_shock / 100.0)

        base_ebit = q_revenue * (base_op_margin_pct / 100.0)
        cost_shock_pct = (
            fx_cost_impact_pct * pass_through
            + profile["cpi_cost_passthrough"] * cpi_shock_pct_pts * pass_through
        )
        base_opex = q_revenue - base_ebit
        sim_opex = base_opex * (1.0 + cost_shock_pct / 100.0)
        sim_ebit = sim_revenue - sim_opex

        base_q_interest = floating_debt * (BASELINE_MACRO["prime_rate_pct"] / 100.0) / 4.0
        sim_q_interest = (
            floating_debt
            * ((BASELINE_MACRO["prime_rate_pct"] + rate_change_pct * pass_through) / 100.0)
            / 4.0
        )
        q_interest_delta = sim_q_interest - base_q_interest

        base_net_before_tax = base_ebit - base_q_interest
        sim_net_before_tax = sim_ebit - sim_q_interest
        q_net_delta = sim_net_before_tax - base_net_before_tax

        ebit_delta = sim_ebit - base_ebit
        cum_ebit_delta += ebit_delta
        cum_interest_delta += q_interest_delta
        cum_net_cash_delta += q_net_delta

        sim_op_margin = (sim_ebit / sim_revenue * 100.0) if sim_revenue else 0.0

        quarters.append(
            {
                "quarter": f"Q{q}",
                "revenue": round(sim_revenue, 2),
                "ebit": round(sim_ebit, 2),
                "ebit_delta": round(ebit_delta, 2),
                "op_margin_pct": round(sim_op_margin, 2),
                "interest_delta": round(q_interest_delta, 2),
                "net_pre_tax_delta": round(q_net_delta, 2),
            }
        )

    return {
        "sector_label": profile["label"],
        "baseline_macro": BASELINE_MACRO,
        "summary": {
            "4q_ebit_impact": round(cum_ebit_delta, 2),
            "4q_extra_interest": round(cum_interest_delta, 2),
            "4q_net_pre_tax_impact": round(cum_net_cash_delta, 2),
            "q4_operating_margin_pct": quarters[-1]["op_margin_pct"],
            "base_operating_margin_pct": round(base_op_margin_pct, 2),
        },
        "quarters": quarters,
    }


@app.route("/")
def index():
    return render_template("index.html", baseline=BASELINE_MACRO, sectors=SECTOR_PROFILES)


@app.route("/api/simulate", methods=["POST"])
def api_simulate():
    data = request.get_json(force=True) or {}
    return jsonify(simulate_business(data))


if __name__ == "__main__":
    app.run(debug=True, port=5000)