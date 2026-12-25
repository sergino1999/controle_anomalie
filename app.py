"""
app.py - Tableau de bord de contrôle qualité - Enquête Santé-Éducation (SCN 2008)
INS Congo · HISWACA
Lancer :  streamlit run app.py
"""
import hmac
import io
import os
import re

import altair as alt
import pandas as pd
import requests
import streamlit as st

import controles as ct
import export as ex
from logos import HISWACA, INS

_v = tuple(int(x) for x in re.findall(r"\d+", st.__version__)[:2])
ETIRER = {"width": "stretch"} if _v >= (1, 50) else {"use_container_width": True}  # compatible toutes versions

st.set_page_config(page_title="Contrôle qualité - Enquête Santé-Éducation", page_icon="📊", layout="wide")

# ------------------------------------------------------------------ palette
VERT, BLEU, CIEL, OR, ROUGE, GRIS = "#1E7A3C", "#0B3C5D", "#1D6AA5", "#E0A526", "#C0392B", "#5B6B7A"
COL_GRAV = {"Erreur": ROUGE, "Alerte": OR, "Info": CIEL}
COL_MOD = {"Éducation": VERT, "Santé": CIEL}
EMOJI = {"Erreur": "🔴", "Alerte": "🟠", "Info": "🔵"}


def forcer_theme_clair():
    """Écrit .streamlit/config.toml (thème clair) s'il n'existe pas : effectif au prochain lancement."""
    dossier = os.path.join(os.getcwd(), ".streamlit")
    fichier = os.path.join(dossier, "config.toml")
    if not os.path.exists(fichier):
        try:
            os.makedirs(dossier, exist_ok=True)
            with open(fichier, "w", encoding="utf-8") as f:
                f.write('[theme]\nbase="light"\nprimaryColor="#1E7A3C"\nbackgroundColor="#F3F6F9"\n'
                        'secondaryBackgroundColor="#FFFFFF"\ntextColor="#1B2A38"\n')
        except OSError:
            pass


forcer_theme_clair()

st.markdown(
    f"""
<style>
.stApp {{background:#F3F6F9;}}
.block-container {{padding-top: 1rem; max-width: 1500px;}}
section[data-testid="stSidebar"] {{background:#FFFFFF; border-right:1px solid #DCE5EC;}}
.entete {{display:flex; align-items:center; justify-content:space-between; gap:1rem; background:#FFFFFF;
         border:1px solid #DCE5EC; border-radius:12px 12px 0 0; padding:.6rem 1.6rem;}}
.entete img {{height:88px; width:auto;}}
.entete .titre {{text-align:center; flex:1;}}
.entete .rep {{color:{VERT}; font-weight:700; font-size:.8rem; letter-spacing:.12em; text-transform:uppercase;}}
.entete h1 {{color:{BLEU}; font-size:1.7rem; margin:.15rem 0 .1rem 0; padding:0;}}
.entete p {{color:{GRIS}; font-size:.9rem; margin:0;}}
.drapeau {{height:6px; border-radius:0 0 12px 12px; margin-bottom:1.1rem;
          background:linear-gradient(90deg,{VERT} 0 33.3%,{OR} 33.3% 66.6%,{ROUGE} 66.6% 100%);}}
.carte {{background:#FFFFFF; border:1px solid #DCE5EC; border-radius:10px; padding:.85rem 1rem; height:100%;
         box-shadow:0 1px 3px rgba(11,60,93,.06);}}
.carte .c-t {{color:{GRIS}; font-size:.78rem; font-weight:600; text-transform:uppercase; letter-spacing:.04em;}}
.carte .c-v {{font-size:1.9rem; font-weight:800; line-height:1.25;}}
.carte .c-s {{color:{GRIS}; font-size:.8rem;}}
.titre-section {{color:{BLEU}; font-weight:700; font-size:1.05rem; margin:1rem 0 .3rem 0;
                border-left:5px solid {VERT}; padding-left:.6rem;}}
.stTabs [data-baseweb="tab-list"] {{gap:.3rem; border-bottom:2px solid #DCE5EC;}}
.stTabs [data-baseweb="tab"] {{background:#E8EFF5; border-radius:8px 8px 0 0; padding:.5rem 1rem; color:{BLEU};}}
.stTabs [aria-selected="true"] {{background:{BLEU}; color:#FFFFFF !important;}}
.pied {{text-align:center; color:{GRIS}; font-size:.78rem; margin-top:2rem;}}
</style>
<div class="entete">
  <img src="data:image/png;base64,{HISWACA}" alt="HISWACA"/>
  <div class="titre">
    <div class="rep">République du Congo · Institut National de la Statistique</div>
    <h1>Contrôle de la qualité des données</h1>
    <p>Enquête Santé-Éducation · Secteur privé · Comptabilité nationale (SCN 2008)</p>
  </div>
  <img src="data:image/png;base64,{INS}" alt="INS"/>
</div>
<div class="drapeau"></div>
""",
    unsafe_allow_html=True,
)


# ------------------------------------------------------------------ utilitaires d'affichage
def secret(cle: str) -> str:
    try:
        return st.secrets.get(cle, "")
    except Exception:  # pas de fichier secrets.toml
        return ""


def verifier_acces():
    """Si APP_PASSWORD est défini dans les secrets, demande un mot de passe avant d'afficher quoi que ce soit."""
    mdp = secret("APP_PASSWORD")
    if not mdp or st.session_state.get("acces_ok"):
        return
    saisie = st.text_input("🔒 Mot de passe d'accès", type="password")
    if saisie:
        if hmac.compare_digest(saisie.encode(), str(mdp).encode()):
            st.session_state["acces_ok"] = True
            (getattr(st, "rerun", None) or st.experimental_rerun)()
        else:
            st.error("Mot de passe incorrect.")
    st.stop()


def carte(titre, valeur, sous="", couleur=BLEU):
    return (f'<div class="carte" style="border-top:4px solid {couleur}"><div class="c-t">{titre}</div>'
            f'<div class="c-v" style="color:{couleur}">{valeur}</div><div class="c-s">{sous}&nbsp;</div></div>')


def section(texte):
    st.markdown(f'<div class="titre-section">{texte}</div>', unsafe_allow_html=True)


def tableau(df, hauteur=None, masquer_index=True, config=None):
    """st.dataframe avec repli automatique si la version de Streamlit est ancienne."""
    kw = dict(ETIRER)
    if hauteur:
        kw["height"] = hauteur
    try:
        st.dataframe(df, hide_index=masquer_index, column_config=config, **kw)
    except TypeError:
        st.dataframe(df.reset_index(drop=True) if masquer_index else df, **kw)


def graphique(ch):
    st.altair_chart(ch, **ETIRER)


def fcfa(v):
    if pd.isna(v):
        return "n/d"
    a = abs(v)
    if a >= 1e9:
        return f"{v / 1e9:,.2f} Md".replace(",", " ")
    if a >= 1e6:
        return f"{v / 1e6:,.1f} M".replace(",", " ")
    return f"{v:,.0f}".replace(",", " ")


def nombre(v):
    return "n/d" if pd.isna(v) else f"{v:,.0f}".replace(",", " ")


# ------------------------------------------------------------------ chargement des données
@st.cache_data(show_spinner="Téléchargement des données depuis Kobo…", ttl=300)
def charger_kobo(serveur: str, token: str, uid: str) -> pd.DataFrame:
    url = f"{serveur.rstrip('/')}/api/v2/assets/{uid}/data/?format=json&limit=1000"
    entetes, lignes = {"Authorization": f"Token {token}"}, []
    while url:
        r = requests.get(url, headers=entetes, timeout=90)
        r.raise_for_status()
        j = r.json()
        lignes += j.get("results", [])
        url = j.get("next")
    return pd.DataFrame(lignes)


@st.cache_data(show_spinner="Lecture du fichier…")
def lire_fichier(contenu: bytes, nom: str) -> pd.DataFrame:
    if nom.lower().endswith(".csv"):
        return pd.read_csv(io.BytesIO(contenu), sep=None, engine="python", dtype=str)
    return pd.read_excel(io.BytesIO(contenu), dtype=str)


@st.cache_data(show_spinner="Contrôle en cours…")
def calculer(df: pd.DataFrame, params: dict):
    return ct.executer_controles(df, params)


# ------------------------------------------------------------------ accès + barre latérale
verifier_acces()

with st.sidebar:
    st.markdown(f"<h3 style='color:{BLEU};margin-top:0'>Source des données</h3>", unsafe_allow_html=True)
    source = st.radio("Provenance", ["API Kobo", "Fichier exporté (xlsx / csv)"], label_visibility="collapsed")
    df_brut = None
    if source == "API Kobo":
        auto = bool(secret("KOBO_TOKEN") and secret("KOBO_ASSET_UID"))
        if auto:
            serveur = secret("KOBO_SERVER") or "https://kf.kobotoolbox.org"
            token, uid = secret("KOBO_TOKEN"), secret("KOBO_ASSET_UID")
            st.caption("🔒 Connexion à Kobo configurée par l'administrateur. Les données se mettent à jour toutes les 5 minutes.")
            if st.button("🔄 Actualiser maintenant", type="primary", **ETIRER):
                charger_kobo.clear()
            try:
                df_brut = charger_kobo(serveur, token, uid)
            except Exception as e:  # noqa: BLE001
                st.error(f"Échec de connexion à Kobo : {e}")
        else:
            serveur = st.selectbox("Serveur", ["https://kf.kobotoolbox.org", "https://kc.kobotoolbox.org"],
                                   help="L'API v2 est servie par kf.kobotoolbox.org. Gardez kf sauf erreur.")
            token = st.text_input("Jeton d'API", type="password", help="Kobo > Compte > Sécurité > Clé API")
            uid = st.text_input("Identifiant du formulaire (UID)", help="Dans l'URL du projet : .../forms/<UID>/...")
            if st.button("📥 Charger / actualiser", type="primary", **ETIRER):
                charger_kobo.clear()
                st.session_state["go_kobo"] = True
            if st.session_state.get("go_kobo") and token and uid:
                try:
                    df_brut = charger_kobo(serveur, token, uid)
                except Exception as e:  # noqa: BLE001
                    st.error(f"Échec de connexion : {e}")
    else:
        f = st.file_uploader("Export Kobo (données)", type=["xlsx", "csv"])
        if f:
            df_brut = lire_fichier(f.getvalue(), f.name)

    st.markdown(f"<h3 style='color:{BLEU}'>Seuils de contrôle</h3>", unsafe_allow_html=True)
    params = {}
    with st.expander("Ajuster les seuils"):
        for cle, val in ct.PARAMS_DEFAUT.items():
            if isinstance(val, float):
                params[cle] = st.number_input(cle, value=float(val), step=0.05 if val < 10 else 1.0)
            else:
                params[cle] = st.number_input(cle, value=int(val), step=1)

if df_brut is None or df_brut.empty:
    st.info("👈 Connectez-vous à Kobo ou chargez un export pour lancer les contrôles.")
    st.stop()

anom, A, dfp = calculer(df_brut, params)

# ------------------------------------------------------------------ préparation commune
dfp = dfp.copy()
dfp["_module_lib"] = dfp["module"].map({"edu": "Éducation", "san": "Santé"}).fillna(dfp["module"])
col_agent = dfp["code_agent"].astype(str) if "code_agent" in dfp.columns else pd.Series("", index=dfp.index)
col_id = dfp["id_questionnaire"].astype(str) if "id_questionnaire" in dfp.columns else pd.Series("", index=dfp.index)
n_q = len(dfp)
n_edu, n_san = int((dfp["module"] == "edu").sum()), int((dfp["module"] == "san").sum())
nb = {g: int((anom["Gravité"] == g).sum()) if len(anom) else 0 for g in ("Erreur", "Alerte", "Info")}
q_err = anom.loc[anom["Gravité"] == "Erreur", "N° questionnaire"].nunique() if len(anom) else 0
q_any = anom["N° questionnaire"].nunique() if len(anom) else 0
conformite = (n_q - q_err) / n_q if n_q else 0
col_conf = VERT if conformite >= 0.9 else (OR if conformite >= 0.75 else ROUGE)
n_agents = col_agent[col_agent.str.strip() != ""].nunique()

t1, t2, t3, t4, t5, t6, t7 = st.tabs(["📊 Tableau de bord", "💰 Économie", "👥 Enquêteurs", "🧾 Anomalies",
                                      "🏥 Fiche établissement", "🗄️ Base de données", "📘 Règles"])

# ================================================================== TABLEAU DE BORD
with t1:
    k = st.columns(5)
    k[0].markdown(carte("Questionnaires reçus", n_q, f"Éducation {n_edu} · Santé {n_san}", BLEU), unsafe_allow_html=True)
    k[1].markdown(carte("Taux de conformité", f"{conformite:.0%}", "questionnaires sans erreur", col_conf), unsafe_allow_html=True)
    k[2].markdown(carte("Anomalies détectées", len(anom), f"{nb['Erreur']} erreurs · {nb['Alerte']} alertes · {nb['Info']} infos", OR), unsafe_allow_html=True)
    k[3].markdown(carte("Questionnaires à corriger", q_err, "contenant au moins une erreur", ROUGE), unsafe_allow_html=True)
    k[4].markdown(carte("Enquêteurs actifs", n_agents, f"{n_q - q_any} questionnaires 100 % propres", VERT), unsafe_allow_html=True)

    if anom.empty:
        st.success("Aucune anomalie détectée sur les données chargées.")
    else:
        g1, g2 = st.columns([1, 2])
        with g1:
            section("Répartition par gravité")
            d = anom.groupby("Gravité").size().reset_index(name="Nombre")
            graphique(alt.Chart(d).mark_arc(innerRadius=62, outerRadius=105).encode(
                theta="Nombre:Q",
                color=alt.Color("Gravité:N", scale=alt.Scale(domain=list(COL_GRAV), range=list(COL_GRAV.values())),
                                legend=alt.Legend(orient="bottom", title=None)),
                tooltip=["Gravité", "Nombre"]).properties(height=270))
        with g2:
            section("Contrôles les plus déclenchés")
            d = anom.groupby(["Code", "Contrôle", "Gravité"]).size().reset_index(name="Nombre")
            d["Libellé"] = d["Code"] + " · " + d["Contrôle"].str.slice(0, 48)
            d = d.sort_values("Nombre", ascending=False).head(10)
            graphique(alt.Chart(d).mark_bar().encode(
                x=alt.X("Nombre:Q", title="Nombre d'anomalies"),
                y=alt.Y("Libellé:N", sort="-x", title=None),
                color=alt.Color("Gravité:N", scale=alt.Scale(domain=list(COL_GRAV), range=list(COL_GRAV.values())), legend=None),
                tooltip=["Code", "Contrôle", "Gravité", "Nombre"]).properties(height=270))

    c1, c2 = st.columns(2)
    with c1:
        section("Collecte par département")
        d = dfp.groupby(["_departement", "_module_lib"]).size().reset_index(name="Questionnaires")
        d.columns = ["Département", "Module", "Questionnaires"]
        graphique(alt.Chart(d).mark_bar().encode(
            x=alt.X("Questionnaires:Q"), y=alt.Y("Département:N", sort="-x", title=None),
            color=alt.Color("Module:N", scale=alt.Scale(domain=list(COL_MOD), range=list(COL_MOD.values())),
                            legend=alt.Legend(orient="bottom", title=None)),
            tooltip=["Département", "Module", "Questionnaires"]).properties(height=300))
    with c2:
        section("Rythme de collecte")
        jours = pd.to_datetime(dfp["date_entretien"] if "date_entretien" in dfp.columns else pd.Series(index=dfp.index, dtype=str),
                               errors="coerce")
        if jours.notna().sum() == 0 and "start" in dfp.columns:
            jours = pd.to_datetime(dfp["start"], errors="coerce", utc=True).dt.tz_localize(None)
        d = jours.dropna().dt.normalize().value_counts().sort_index().reset_index()
        d.columns = ["Jour", "Questionnaires"]
        if len(d):
            d["Cumul"] = d["Questionnaires"].cumsum()
            barres = alt.Chart(d).mark_bar(color=CIEL, opacity=.8).encode(x=alt.X("Jour:T", title=None), y="Questionnaires:Q",
                                                                          tooltip=["Jour:T", "Questionnaires"])
            ligne = alt.Chart(d).mark_line(color=VERT, point=True).encode(x="Jour:T", y=alt.Y("Cumul:Q", title="Cumul"),
                                                                         tooltip=["Jour:T", "Cumul"])
            graphique(alt.layer(barres, ligne).resolve_scale(y="independent").properties(height=300))
        else:
            st.caption("Dates d'entretien indisponibles.")

# ================================================================== ÉCONOMIE
with t2:
    f1, f2 = st.columns(2)
    mod_sel = f1.selectbox("Module", ["Tous", "Éducation", "Santé"])
    an_sel = f2.selectbox("Année", list(ct.ANNEES), index=len(ct.ANNEES) - 1)
    masque = pd.Series(True, index=dfp.index) if mod_sel == "Tous" else (dfp["_module_lib"] == mod_sel)
    tot = {k_: A.loc[masque, f"{k_}_{an_sel}"].sum(min_count=1) for k_ in ("prod", "ci", "va", "ms")}
    part_va = tot["va"] / tot["prod"] if tot["prod"] else float("nan")
    lo, hi = params["coef_tech_min"], params["coef_tech_max"]
    coef_glob = tot["ci"] / tot["prod"] if pd.notna(tot["prod"]) and tot["prod"] != 0 else float("nan")
    col_coef = GRIS if pd.isna(coef_glob) else (VERT if lo <= coef_glob <= hi else ROUGE)
    sub1, sub2 = st.tabs(["Vue d'ensemble", "Coefficient technique"])
    with sub1:
        e = st.columns(6)
        e[0].markdown(carte("Production", fcfa(tot["prod"]), f"FCFA · {an_sel}", VERT), unsafe_allow_html=True)
        e[1].markdown(carte("Consommation intermédiaire", fcfa(tot["ci"]), f"FCFA · {an_sel}", OR), unsafe_allow_html=True)
        e[2].markdown(carte("Valeur ajoutée", fcfa(tot["va"]), f"FCFA · {an_sel}", BLEU), unsafe_allow_html=True)
        e[3].markdown(carte("Masse salariale", fcfa(tot["ms"]), f"FCFA · {an_sel}", CIEL), unsafe_allow_html=True)
        e[4].markdown(carte("Coefficient technique", "n/d" if pd.isna(coef_glob) else f"{coef_glob:.0%}",
                            f"CI / production · cible {lo:.0%}-{hi:.0%}", col_coef), unsafe_allow_html=True)
        e[5].markdown(carte("VA / Production", "n/d" if pd.isna(part_va) else f"{part_va:.0%}", "taux de valeur ajoutée", GRIS), unsafe_allow_html=True)
        st.caption("Totaux bruts des données collectées (non redressés, valeurs -9 ignorées). Les anomalies non corrigées peuvent les fausser.")

        section("Évolution 2022-2024")
        lignes = []
        for a in ct.ANNEES:
            for cle, lib in (("prod", "Production"), ("ci", "Consommation intermédiaire"), ("va", "Valeur ajoutée"), ("ms", "Masse salariale")):
                lignes.append({"Année": str(a), "Indicateur": lib, "Montant (M FCFA)": A.loc[masque, f"{cle}_{a}"].sum() / 1e6})
        d = pd.DataFrame(lignes)
        ordre = ["Production", "Consommation intermédiaire", "Valeur ajoutée", "Masse salariale"]
        graphique(alt.Chart(d).mark_bar().encode(
            x=alt.X("Indicateur:N", sort=ordre, title=None, axis=alt.Axis(labels=False, ticks=False)),
            y=alt.Y("Montant (M FCFA):Q"),
            color=alt.Color("Indicateur:N", sort=ordre, scale=alt.Scale(domain=ordre, range=[VERT, OR, BLEU, CIEL]),
                            legend=alt.Legend(orient="bottom", title=None)),
            column=alt.Column("Année:N", title=None),
            tooltip=["Année", "Indicateur", "Montant (M FCFA)"]).properties(height=280, width=160))

        section(f"10 plus grands établissements par production ({an_sel})")
        top = pd.DataFrame({
            "Établissement": dfp["_etab"], "Module": dfp["_module_lib"], "Département": dfp["_departement"],
            "Production": A[f"prod_{an_sel}"], "Consommation interm.": A[f"ci_{an_sel}"], "Valeur ajoutée": A[f"va_{an_sel}"],
        })[masque].sort_values("Production", ascending=False).head(10)
        for c_ in ("Production", "Consommation interm.", "Valeur ajoutée"):
            top[c_] = top[c_].map(nombre)
        tableau(top)

    with sub2:
        st.markdown(f"**Coefficient technique = consommation intermédiaire / production.** "
                    f"Intervalle de conformité : **{lo:.0%} à {hi:.0%}** (réglable dans la barre latérale).")
        ci_s = A.loc[masque, f"ci_{an_sel}"]
        prod_s = A.loc[masque, f"prod_{an_sel}"]
        coef_e = ci_s / prod_s.where(prod_s != 0)
        calc = coef_e.notna()
        dans = int(((coef_e >= lo) & (coef_e <= hi)).sum())
        bas, haut = int((coef_e < lo).sum()), int((coef_e > hi).sum())
        n_calc = int(calc.sum())
        k2 = st.columns(4)
        k2[0].markdown(carte("Coefficient global", "n/d" if pd.isna(coef_glob) else f"{coef_glob:.0%}",
                             f"Σ CI / Σ production · {an_sel}", col_coef), unsafe_allow_html=True)
        k2[1].markdown(carte("Dans l'intervalle", dans, f"{dans / n_calc:.0%} des établissements" if n_calc else "", VERT), unsafe_allow_html=True)
        k2[2].markdown(carte("Hors intervalle", bas + haut, f"{bas} trop bas · {haut} trop élevé", ROUGE), unsafe_allow_html=True)
        k2[3].markdown(carte("Médiane", "n/d" if not n_calc else f"{coef_e.median():.0%}", "coefficient par établissement", BLEU), unsafe_allow_html=True)

        section("Évolution du coefficient global 2022-2024")
        lg = []
        for lib, m_ in (("Ensemble", pd.Series(True, index=dfp.index)), ("Éducation", dfp["_module_lib"] == "Éducation"),
                        ("Santé", dfp["_module_lib"] == "Santé")):
            for a_ in ct.ANNEES:
                p_, c_ = A.loc[m_, f"prod_{a_}"].sum(min_count=1), A.loc[m_, f"ci_{a_}"].sum(min_count=1)
                if pd.notna(p_) and pd.notna(c_) and p_ != 0:
                    lg.append({"Année": str(a_), "Série": lib, "Coefficient (%)": round(c_ / p_ * 100, 1)})
        if lg:
            d = pd.DataFrame(lg)
            bande = pd.DataFrame({"Limite": [lo * 100, hi * 100]})
            courbes = alt.Chart(d).mark_line(point=True).encode(
                x=alt.X("Année:N", title=None), y=alt.Y("Coefficient (%):Q"),
                color=alt.Color("Série:N", scale=alt.Scale(domain=["Ensemble", "Éducation", "Santé"], range=[BLEU, VERT, CIEL]),
                                legend=alt.Legend(orient="bottom", title=None)),
                tooltip=["Année", "Série", "Coefficient (%)"])
            regles_ = alt.Chart(bande).mark_rule(color=ROUGE, strokeDash=[5, 4]).encode(y="Limite:Q")
            graphique(alt.layer(courbes, regles_).properties(height=260))
            st.caption("Les traits rouges en pointillés marquent les bornes de l'intervalle de conformité.")

        section(f"Distribution par établissement ({an_sel})")
        vals = (coef_e[calc] * 100)
        if len(vals):
            plafond = float(vals.quantile(0.95))
            d = pd.DataFrame({"Coefficient (%)": vals[vals <= plafond]})
            histo = alt.Chart(d).mark_bar(color=CIEL, opacity=.85).encode(
                x=alt.X("Coefficient (%):Q", bin=alt.Bin(maxbins=30)), y=alt.Y("count():Q", title="Établissements"))
            bande = pd.DataFrame({"Limite": [lo * 100, hi * 100]})
            graphique(alt.layer(histo, alt.Chart(bande).mark_rule(color=ROUGE, strokeDash=[5, 4]).encode(x="Limite:Q")).properties(height=240))
            st.caption(f"Affichage limité aux 95 % des valeurs les plus basses (jusqu'à {plafond:,.0f} %).".replace(",", " "))

        section("Détail par établissement")
        seul = st.checkbox("Afficher uniquement les établissements hors intervalle", value=True)
        statut = pd.Series("Non calculable", index=coef_e.index)
        statut[(coef_e >= lo) & (coef_e <= hi)] = "✅ Dans l'intervalle"
        statut[coef_e < lo] = "❌ Trop bas"
        statut[coef_e > hi] = "❌ Trop élevé"
        det = pd.DataFrame({
            "Établissement": dfp.loc[masque, "_etab"], "Module": dfp.loc[masque, "_module_lib"],
            "Département": dfp.loc[masque, "_departement"],
            "Production": A.loc[masque, f"prod_{an_sel}"].map(nombre), "Consommation interm.": ci_s.map(nombre),
            "Coefficient": coef_e.map(lambda v: "n/d" if pd.isna(v) else f"{v:.0%}"), "Statut": statut,
        })
        if seul:
            det = det[det["Statut"].str.startswith("❌")]
        tableau(det, hauteur=420)

# ================================================================== ENQUÊTEURS
with t3:
    base = pd.DataFrame({"Agent": col_agent, "Questionnaire": col_id})
    par_agent = base.groupby("Agent").size().rename("Questionnaires").to_frame()
    if len(anom):
        an_ag = anom.assign(Agent=anom["Agent"].astype(str))
        par_agent["Erreurs"] = an_ag[an_ag["Gravité"] == "Erreur"].groupby("Agent").size()
        par_agent["Alertes"] = an_ag[an_ag["Gravité"] == "Alerte"].groupby("Agent").size()
        par_agent["Q. avec erreur"] = an_ag[an_ag["Gravité"] == "Erreur"].groupby("Agent")["N° questionnaire"].nunique()
        par_agent.insert(0, "Superviseur", an_ag.groupby("Agent")["Superviseur"].first())
    for c_ in ("Erreurs", "Alertes", "Q. avec erreur"):
        if c_ not in par_agent.columns:
            par_agent[c_] = 0
    par_agent[["Erreurs", "Alertes", "Q. avec erreur"]] = par_agent[["Erreurs", "Alertes", "Q. avec erreur"]].fillna(0).astype(int)
    par_agent["% sans erreur"] = ((1 - par_agent["Q. avec erreur"] / par_agent["Questionnaires"]) * 100).round(0)
    par_agent = par_agent.reset_index().sort_values(["Q. avec erreur", "Erreurs"], ascending=False)

    section("Anomalies par enquêteur")
    if len(anom):
        d = anom.assign(Agent=anom["Agent"].astype(str)).groupby(["Agent", "Gravité"]).size().reset_index(name="Nombre")
        graphique(alt.Chart(d).mark_bar().encode(
            x=alt.X("Agent:N", sort="-y", title=None), y="Nombre:Q",
            color=alt.Color("Gravité:N", scale=alt.Scale(domain=list(COL_GRAV), range=list(COL_GRAV.values())),
                            legend=alt.Legend(orient="bottom", title=None)),
            tooltip=["Agent", "Gravité", "Nombre"]).properties(height=280))
    section("Classement de la qualité")
    try:
        cfg = {"% sans erreur": st.column_config.ProgressColumn("% sans erreur", min_value=0, max_value=100, format="%d %%")}
    except AttributeError:
        cfg = None
    tableau(par_agent, config=cfg)
    st.caption("Utile pour le débriefing : les enquêteurs en haut de la liste ont le plus de questionnaires à reprendre.")

# ================================================================== ANOMALIES
with t4:
    if anom.empty:
        st.success("Rien à traiter.")
    else:
        f1, f2, f3, f4 = st.columns(4)
        grav = f1.multiselect("Gravité", ["Erreur", "Alerte", "Info"], default=["Erreur", "Alerte"])
        mod = f2.multiselect("Module", sorted(anom["Module"].unique()))
        ag = f3.multiselect("Agent", sorted(anom["Agent"].astype(str).unique()))
        regle = f4.multiselect("Contrôle", sorted(anom["Code"].unique()))
        vue = anom[anom["Gravité"].isin(grav)]
        if mod:
            vue = vue[vue["Module"].isin(mod)]
        if ag:
            vue = vue[vue["Agent"].astype(str).isin(ag)]
        if regle:
            vue = vue[vue["Code"].isin(regle)]
        r1, r2 = st.columns([2, 1])
        recherche = r1.text_input("Rechercher (établissement, N° questionnaire…)")
        mode = r2.radio("Affichage", ["Par anomalie", "Par questionnaire"], horizontal=True)
        if recherche:
            vue = vue[vue.astype(str).apply(lambda c: c.str.contains(recherche, case=False, na=False)).any(axis=1)]

        if mode == "Par anomalie":
            aff = vue.copy()
            aff.insert(0, " ", aff["Gravité"].map(EMOJI))
            st.caption(f"{len(vue)} anomalie(s) affichée(s)")
            tableau(aff.drop(columns=["ID Kobo"]), hauteur=520)
        else:
            if len(vue):
                g = vue.groupby(["N° questionnaire", "Établissement", "Agent", "Module"]).agg(
                    Erreurs=("Gravité", lambda s: int((s == "Erreur").sum())),
                    Alertes=("Gravité", lambda s: int((s == "Alerte").sum())),
                    Contrôles=("Code", lambda s: ", ".join(sorted(set(s))))).reset_index()
                g = g.sort_values(["Erreurs", "Alertes"], ascending=False)
                st.caption(f"{len(g)} questionnaire(s) concerné(s), à reprendre en priorité dans l'ordre affiché")
                tableau(g, hauteur=520)
            else:
                st.info("Aucun résultat avec ces filtres.")

        def export_excel() -> bytes:
            buf = io.BytesIO()
            with pd.ExcelWriter(buf, engine="openpyxl") as w:
                vue.to_excel(w, sheet_name="Anomalies", index=False)
                for ag_, d in anom.groupby("Agent"):
                    nom = re.sub(r"[\\/*?:\[\]]", "_", f"Agent {ag_}")[:31]
                    d.to_excel(w, sheet_name=nom, index=False)
            return buf.getvalue()

        st.download_button("⬇️ Télécharger en Excel (une feuille par agent)", export_excel(),
                           file_name="anomalies_enquete.xlsx", type="primary")

# ================================================================== FICHE
with t5:
    libelles = col_id + " - " + dfp["_etab"].astype(str)
    choix = st.selectbox("Questionnaire", libelles.index, format_func=lambda i: libelles.loc[i])
    st.markdown(f"**Module :** {dfp.loc[choix, '_module_lib']} · **Département :** {dfp.loc[choix, '_departement']} · "
                f"**Agent :** {col_agent.loc[choix]}")
    tab = ct.fiche(A, choix)
    d = tab.loc[["Production", "Consommation intermédiaire", "Valeur ajoutée"]].reset_index()
    d = d.rename(columns={"index": "Indicateur"}).melt("Indicateur", var_name="Année", value_name="Montant (FCFA)")
    graphique(alt.Chart(d).mark_bar().encode(
        x=alt.X("Indicateur:N", title=None, axis=alt.Axis(labels=False, ticks=False)), y="Montant (FCFA):Q",
        color=alt.Color("Indicateur:N", scale=alt.Scale(range=[VERT, OR, BLEU]), legend=alt.Legend(orient="bottom", title=None)),
        column=alt.Column("Année:N", title=None), tooltip=["Année", "Indicateur", "Montant (FCFA)"]).properties(height=220, width=140))
    tableau(tab.apply(lambda col: col.map(nombre)).reset_index().rename(columns={"index": "Indicateur"}))
    if len(anom):
        sel = anom[anom["N° questionnaire"].astype(str) == str(col_id.loc[choix])][["Gravité", "Code", "Contrôle", "Année", "Détail"]]
        section("Anomalies de ce questionnaire")
        if len(sel):
            tableau(sel)
        else:
            st.success("Aucune anomalie.")

# ================================================================== BASE DE DONNÉES
with t6:
    @st.cache_data(show_spinner="Préparation des bases…")
    def bases_pretes(_df_brut, _dfp, _A, _anom, cle):
        return ex.preparer_bases(_df_brut, _dfp, _A, _anom)

    cle_cache = f"{len(df_brut)}-{len(anom)}-{sorted(params.items())}"
    bases = bases_pretes(df_brut, dfp, A, anom, cle_cache)
    st.markdown("Téléchargez la base de l'enquête, **séparée par module** (les questions de l'éducation et de la santé sont différentes).")
    st.caption("La base **brute** est la copie fidèle de Kobo. La base **traitée** contient en plus, pour chaque questionnaire : "
               "production, consommation intermédiaire, valeur ajoutée, coefficient technique, masse salariale, cotisations, effectif, "
               "et le contrôle qualité (nombre d'anomalies, codes, statut).")
    version = st.radio("Version", ["Traitée (recommandée)", "Brute"], horizontal=True)
    pref = "traitee" if version.startswith("Traitée") else "brute"
    fmt = st.radio("Format", ["Excel (.xlsx)", "CSV (.csv)"], horizontal=True)
    seul = st.checkbox("Uniquement les questionnaires sans erreur bloquante", value=False,
                       help="Exclut les questionnaires marqués « À corriger ». Utile pour une base prête à l'analyse.",
                       disabled=(pref == "brute"))

    def filtrer(d):
        if pref == "traitee" and seul and "statut_qualite" in d.columns:
            return d[d["statut_qualite"] != "À corriger"]
        return d

    cols = st.columns(2)
    for col, (nom, lib, coul) in zip(cols, (("Education", "Éducation", VERT), ("Sante", "Santé", CIEL))):
        d = filtrer(bases[f"{pref}_{nom}"])
        col.markdown(carte(f"Base {lib}", len(d), f"questionnaires · {d.shape[1]} colonnes", coul), unsafe_allow_html=True)
        if fmt.startswith("Excel"):
            col.download_button(f"⬇️ Télécharger {lib} (Excel)", ex.vers_excel({f"{pref}_{nom}": d}),
                                file_name=f"base_{pref}_{nom.lower()}.xlsx", key=f"x_{pref}_{nom}", type="primary", **ETIRER)
        else:
            col.download_button(f"⬇️ Télécharger {lib} (CSV)", ex.vers_csv(d),
                                file_name=f"base_{pref}_{nom.lower()}.csv", key=f"c_{pref}_{nom}", type="primary", **ETIRER)

    st.markdown("**Les deux modules dans un seul classeur Excel**")
    classeur = {f"{pref}_{n}": filtrer(bases[f"{pref}_{n}"]) for n in ("Education", "Sante")}
    st.download_button("⬇️ Télécharger le classeur complet (2 feuilles)", ex.vers_excel(classeur),
                       file_name=f"base_{pref}_enquete.xlsx", key=f"all_{pref}")

    section("Aperçu")
    apercu = st.selectbox("Module", ["Éducation", "Santé"])
    d = filtrer(bases[f"{pref}_{'Education' if apercu == 'Éducation' else 'Sante'}"])
    tableau(d.head(50), hauteur=380)
    st.caption("Aperçu limité aux 50 premières lignes. Le fichier téléchargé contient toutes les lignes.")

# ================================================================== RÈGLES
with t7:
    st.caption("Convention du questionnaire : -9 = information non disponible (ignorée dans les calculs).")
    regles = pd.DataFrame([(k_, v[0], v[1], v[2]) for k_, v in ct.CATALOGUE.items()],
                          columns=["Code", "Gravité", "Contrôle", "Principe"])
    tableau(regles, hauteur=600)

st.markdown('<div class="pied">Institut National de la Statistique du Congo · Projet HISWACA — outil de contrôle qualité des données</div>',
            unsafe_allow_html=True)
