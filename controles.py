"""
controles.py - Moteur de contrôle des incohérences
Enquête Santé-Éducation (secteur privé) - SCN 2008 - formulaire Kobo INS_SANTE_EDU_SCN2008_v2

Toute la logique est ici (pandas pur), indépendante de l'interface.
Convention du questionnaire : -9 = "information non disponible" (traité comme valeur manquante).
"""
from __future__ import annotations

import re
import numpy as np
import pandas as pd

ANNEES = (2022, 2023, 2024)
NA = -9
DEPARTEMENTS = {
    "1": "Kouilou", "2": "Niari", "3": "Lékoumou", "4": "Bouenza", "5": "Pool",
    "6": "Plateaux", "7": "Cuvette", "8": "Cuvette-Ouest", "9": "Sangha",
    "10": "Likouala", "11": "Brazzaville", "12": "Pointe-Noire",
}

# --------------------------------------------------------------------------------------
# Seuils modifiables (surchargés depuis l'interface)
# --------------------------------------------------------------------------------------
PARAMS_DEFAUT = {
    "duree_min_minutes": 15,          # entretien plus court = suspect
    "salaire_mensuel_min": 30_000,    # FCFA / personne / mois
    "salaire_mensuel_max": 3_000_000,
    "cotisation_max": 0.50,           # cotisations sociales / masse salariale
    "coef_tech_min": 0.30,            # coefficient technique = consommation intermédiaire / production
    "coef_tech_max": 0.40,
    "production_min": 50_000,         # FCFA/an : en dessous, erreur d'unité probable
    "production_max": 100_000_000_000,
    "invest_sur_prod_max": 5.0,       # investissements > 5 x production
    "variation_annuelle_max": 4.0,    # x4 ou /4 d'une année à l'autre
    "part_nd_max": 0.30,              # part de réponses -9 tolérée
    "eleves_par_personnel_max": 80,
    "ratio_scolarite_min": 0.40,      # encaissé / (élèves x prix)
    "ratio_scolarite_max": 1.50,
    "consult_par_medecin_max": 6000,  # consultations / personnel médical / an
    "ecart_effectif_max": 0.50,       # A1.3 vs section B
    "mad_k": 4.0,                     # sévérité des valeurs atypiques (écarts robustes)
    "n_min_groupe": 8,                # taille mini d'un groupe pour les contrôles statistiques
}

# Catalogue : code -> (gravité par défaut, intitulé, explication)
CATALOGUE = {
    "ID-01": ("Erreur", "Identifiant de questionnaire en double", "Deux soumissions portent le même N° de questionnaire."),
    "ID-02": ("Erreur", "NIU en double", "Le même NIU apparaît dans plusieurs questionnaires du même module."),
    "ID-03": ("Erreur", "Établissement enquêté plusieurs fois", "Le même établissement (etab_id) a été saisi plusieurs fois."),
    "ID-04": ("Alerte", "NIU mal formé", "NIU déclaré mais sans les 17 caractères attendus."),
    "ID-05": ("Erreur", "Code agent invalide", "Le code agent doit comporter 5 caractères."),
    "ID-06": ("Alerte", "Nom du répondant ou de l'établissement manquant", "Champs d'identification vides."),
    "ID-07": ("Alerte", "Année de création incohérente", "Création après 2022 alors qu'une activité 2022 est déclarée."),
    "TPS-01": ("Erreur", "Date d'entretien dans le futur", "La date d'entretien est postérieure à aujourd'hui."),
    "TPS-02": ("Alerte", "Entretien trop court", "Durée (end - start) inférieure au seuil."),
    "EFF-01": ("Info", "Effectif A1.3 très différent de la section B", "Employés au 31/12/2022 (A1.3) vs effectif 2022 de la section B."),
    "COH-01": ("Alerte", "Production déclarée sans aucun personnel", "Production > 0 mais effectif = 0."),
    "COH-02": ("Alerte", "Charges déclarées sans production ni activité", "Charges > 0 alors que production et volume sont nuls."),
    "COH-03": ("Erreur", "Valeur ajoutée négative ou nulle", "La valeur ajoutée (production - consommation intermédiaire) doit être > 0. Erreur si négative, Alerte si nulle."),
    "COH-04": ("Alerte", "Masse salariale supérieure à la production", "Masse salariale > production."),
    "COH-05": ("Alerte", "Production très faible ou très élevée", "Erreur d'unité probable (FCFA)."),
    "COH-06": ("Alerte", "Investissements disproportionnés", "Investissements > k x production."),
    "COH-07": ("Erreur", "Subvention / don / legs : Oui-Non incohérent avec le montant", "Réponse Non avec montant > 0, ou Oui avec montant nul."),
    "COH-08": ("Alerte", "Coefficient technique hors de l'intervalle autorisé", "Consommation intermédiaire / production doit être comprise entre 30 % et 40 % (seuils réglables)."),
    "COH-09": ("Erreur", "Cotisations sociales supérieures ou égales à la masse salariale", "La masse salariale doit être strictement supérieure aux cotisations sociales."),
    "RAT-01": ("Alerte", "Salaire mensuel moyen hors bornes", "Masse salariale / personnel / 12 hors de l'intervalle admis."),
    "RAT-02": ("Info", "Cotisations sociales atypiques", "Cotisations / masse salariale trop élevées, ou nulles avec masse salariale."),
    "RAT-03": ("Alerte", "Consommation intermédiaire / production atypique", "Valeur extrême par rapport aux établissements comparables."),
    "RAT-04": ("Alerte", "Production par personne atypique", "Valeur extrême par rapport aux établissements comparables."),
    "EVO-01": ("Alerte", "Variation annuelle extrême de la production", "Rapport entre deux années consécutives hors bornes."),
    "EVO-02": ("Info", "Variation annuelle extrême de la masse salariale", "Rapport entre deux années consécutives hors bornes."),
    "NR-01": ("Alerte", "Trop de réponses -9 (non disponible)", "Part de -9 supérieure au seuil."),
    "EDU-01": ("Erreur", "Élèves déclarés mais frais de scolarité nuls", "Effectif > 0 et scolarité = 0."),
    "EDU-02": ("Alerte", "Enseignants déclarés sans masse salariale", "Personnel > 0 et masse salariale enseignants = 0."),
    "EDU-03": ("Alerte", "Frais de scolarité par élève atypiques", "Scolarité encaissée / élèves extrême par rapport aux pairs."),
    "EDU-04": ("Alerte", "Trop d'élèves par membre du personnel", "Rapport élèves / personnel supérieur au seuil."),
    "EDU-05": ("Erreur", "Effectifs B (par sexe) différents de H (par classe)", "Total par niveau incohérent entre sections B1 et H."),
    "EDU-06": ("Alerte", "Scolarité encaissée éloignée de élèves x prix", "Comparaison C1 avec Σ(H x I) par niveau."),
    "SAN-01": ("Alerte", "Volume d'activité et recette incohérents", "Volume > 0 sans recette, ou recette > 0 sans volume."),
    "SAN-02": ("Alerte", "Personnel médical sans masse salariale", "Effectif médical > 0 et masse salariale médicale = 0."),
    "SAN-03": ("Alerte", "Recette par consultation atypique", "Valeur extrême par rapport aux pairs."),
    "SAN-04": ("Alerte", "Consultations par personnel médical trop élevées", "Au-dessus du seuil annuel."),
}

# --------------------------------------------------------------------------------------
# Dictionnaire des variables (noms réels du XLSForm)
# --------------------------------------------------------------------------------------
INVEST = ["F1_1", "F1_5", "F1_2", "F1_3", "F1_6", "F1_7", "F1_4", "F2_1", "F2_2", "F2_3",
          "F2_4", "F3_1", "F3_2", "F3_3"]


def champs(module: str, a: int) -> dict[str, list[str]]:
    """Variables à agréger pour un module et une année."""
    if module == "edu":
        return dict(
            prod=[f"e_C1_{i}_tot_{a}" for i in (1, 2, 3, 4)] + [f"e_C2_{i}_tot_{a}" for i in (1, 2, 3, 9)]
                 + [f"e_C3_{i}_tot_{a}" for i in (1, 2, 9)],
            subv=[f"e_C4_{i}_tot_{a}" for i in (1, 2, 3, 4)],
            ci=[f"e_D3_{i}_tot_{a}" for i in (1, 2, 3)] + [f"e_D3_4_tot_{a}"]
               + [f"e_D4_{i}_tot_{a}" for i in (1, 2, 3, 9)]
               + [f"e_D5_tot_{a}", f"e_D6_tot_{a}", f"e_D7_tot_{a}"],
            ms=[f"e_D1_{i}_tot_{a}" for i in (1, 2)],
            cot=[f"e_D2_{i}_tot_{a}" for i in (1, 2)],
            eff=[f"e_tot_ens_{a}"],
            vol=[f"e_tot_eleves_{a}"],
        )
    return dict(
        prod=[f"s_C1_{i}_{a}" for i in (1, 2, 3, 4, 9)] + [f"s_C2_{i}_{a}" for i in (1, 2, 3, 4, 9)],
        subv=[],
        ci=[f"s_D3_{i}_{a}" for i in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11)],
        ms=[f"s_D1_{i}_{a}" for i in (1, 2)],
        cot=[f"s_D2_{i}_{a}" for i in (1, 2)],
        eff=[f"s_B3_1_{a}", f"s_B3_2_{a}"],
        vol=[f"s_B1_1_{a}"],
    )


# --------------------------------------------------------------------------------------
# Utilitaires
# --------------------------------------------------------------------------------------
def normaliser_colonnes(df: pd.DataFrame) -> pd.DataFrame:
    """Kobo exporte parfois 'groupe/sous_groupe/champ' : on garde le nom court du champ."""
    nouveaux, vus = [], set()
    for c in df.columns:
        court = str(c).split("/")[-1].strip()
        if court in vus:
            court = str(c)
        vus.add(court)
        nouveaux.append(court)
    out = df.copy()
    out.columns = nouveaux
    return out


def num(df: pd.DataFrame, col: str, garder_nd: bool = False) -> pd.Series:
    if col not in df.columns:
        return pd.Series(np.nan, index=df.index, dtype=float)
    s = pd.to_numeric(df[col], errors="coerce")
    return s if garder_nd else s.mask(s == NA)


def somme(df: pd.DataFrame, cols: list[str]) -> pd.Series:
    if not cols:
        return pd.Series(np.nan, index=df.index, dtype=float)
    return pd.concat([num(df, c) for c in cols], axis=1).sum(axis=1, min_count=1)


def fm(s: pd.Series) -> pd.Series:
    return s.map(lambda v: "n/d" if pd.isna(v) else f"{v:,.0f}".replace(",", " "))


def txt(df: pd.DataFrame, col: str) -> pd.Series:
    if col not in df.columns:
        return pd.Series("", index=df.index, dtype=object)
    return df[col].fillna("").astype(str).str.strip()


def preparer(df: pd.DataFrame) -> pd.DataFrame:
    df = normaliser_colonnes(df).reset_index(drop=True)
    df["module"] = txt(df, "module").replace({"edu": "edu", "san": "san"})
    code_niv = np.where(df["module"] == "edu", txt(df, "A1_3_2_edu"), txt(df, "A1_3_2_san"))
    df["_groupe"] = df["module"] + "-" + pd.Series(code_niv, index=df.index).astype(str)
    dep = txt(df, "A1_2_1")
    df["_departement"] = dep.map(DEPARTEMENTS).fillna(dep)
    df["_etab"] = txt(df, "A1_1_2").where(txt(df, "A1_1_2") != "", txt(df, "e_nom"))
    return df


def atypiques(ratio: pd.Series, df: pd.DataFrame, k: float, nmin: int) -> tuple[pd.Series, pd.Series]:
    """Valeurs extrêmes (écart robuste médiane/MAD sur le log), par groupe de pairs.
    Renvoie (masque, médiane du groupe). Groupe fin (module-niveau) puis module si trop petit."""
    ratio = ratio.replace([np.inf, -np.inf], np.nan)
    ratio = ratio.where(ratio > 0)
    masque = pd.Series(False, index=df.index)
    mediane = pd.Series(np.nan, index=df.index)
    for cle in ("_groupe", "module"):
        for _, idx in df.groupby(cle).groups.items():
            s = ratio.loc[idx].dropna()
            deja = masque.loc[s.index] | mediane.loc[s.index].notna()
            s = s[~deja]
            if len(s) < nmin:
                continue
            lg = np.log(s)
            med = lg.median()
            mad = (lg - med).abs().median() * 1.4826
            if not mad or np.isnan(mad):
                continue
            z = (lg - med) / mad
            masque.loc[s.index] = z.abs() > k
            mediane.loc[s.index] = np.exp(med)
    return masque, mediane


# --------------------------------------------------------------------------------------
# Agrégats comptables par établissement et par année
# --------------------------------------------------------------------------------------
def agreger(df: pd.DataFrame) -> pd.DataFrame:
    A = pd.DataFrame(index=df.index)
    for a in ANNEES:
        for cle in ("prod", "subv", "ci", "ms", "cot", "eff", "vol"):
            col = pd.Series(np.nan, index=df.index, dtype=float)
            for m in ("edu", "san"):
                col = col.where(df["module"] != m, somme(df, champs(m, a)[cle]))
            A[f"{cle}_{a}"] = col
        A[f"va_{a}"] = A[f"prod_{a}"] - A[f"ci_{a}"]
        A[f"inv_{a}"] = somme(df, [f"{c}_{a}" for c in INVEST])
    return A


# --------------------------------------------------------------------------------------
# Exécution des contrôles
# --------------------------------------------------------------------------------------
def executer_controles(df_brut: pd.DataFrame, params: dict | None = None) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Retourne (anomalies, agrégats, données préparées)."""
    p = {**PARAMS_DEFAUT, **(params or {})}
    df = preparer(df_brut)
    A = agreger(df)
    lignes: list[dict] = []
    edu, san = df["module"] == "edu", df["module"] == "san"

    def F(masque, code, detail="", annee=None, gravite=None):
        masque = masque.fillna(False).astype(bool)
        if not masque.any():
            return
        grav_def, titre, _ = CATALOGUE[code]
        det = detail if isinstance(detail, pd.Series) else pd.Series(detail, index=df.index)
        grav = gravite if isinstance(gravite, pd.Series) else pd.Series(gravite or grav_def, index=df.index)
        for i in df.index[masque]:
            lignes.append(dict(_i=i, code=code, gravite=grav.loc[i], controle=titre,
                               annee=annee if annee else "", detail=det.loc[i]))

    # ---------------- Identification ----------------
    idq = txt(df, "id_questionnaire")
    F((idq != "") & idq.duplicated(keep=False), "ID-01", "N° " + idq)
    niu = txt(df, "NIU").str.upper().str.replace(r"\s", "", regex=True)
    cle = df["module"] + "|" + niu
    F((niu != "") & cle.duplicated(keep=False), "ID-02", "NIU " + niu)
    eid = txt(df, "etab_id")
    F((eid != "") & ~eid.str.startswith("HL-") & eid.duplicated(keep=False), "ID-03", "Établissement " + eid)
    F((txt(df, "niu_dispo") == "1") & (niu.str.len() != 17), "ID-04", "NIU saisi : '" + niu + "' (" + niu.str.len().astype(str) + " car.)")
    agent = txt(df, "code_agent")
    F(agent.str.len() != 5, "ID-05", "Code agent : '" + agent + "'")
    F((txt(df, "A1_1_1") == "") | (txt(df, "A1_1_2") == ""), "ID-06", "Répondant ou nom de l'établissement vide")

    # ---------------- Temps ----------------
    dt = pd.to_datetime(txt(df, "date_entretien"), errors="coerce")
    F(dt > pd.Timestamp.now().normalize(), "TPS-01", "Date saisie : " + dt.dt.strftime("%d/%m/%Y").fillna(""))
    debut = pd.to_datetime(txt(df, "start"), errors="coerce", utc=True)
    fin = pd.to_datetime(txt(df, "end"), errors="coerce", utc=True)
    duree = (fin - debut).dt.total_seconds() / 60
    F(duree < p["duree_min_minutes"], "TPS-02", "Durée : " + duree.round(1).astype(str) + " min")

    creation = num(df, "A1_3_3")
    F((creation > 2022) & (A["prod_2022"] > 0), "ID-07", "Création " + creation.round(0).astype(str) + " mais production 2022 = " + fm(A["prod_2022"]))
    F((creation > pd.Timestamp.now().year) | ((creation < 1900) & creation.notna()), "ID-07", "Année de création : " + creation.astype(str))

    emp_a1 = num(df, "A1_3_4_perm").fillna(0) + num(df, "A1_3_4_temp").fillna(0)
    eff22 = A["eff_2022"]
    ecart = (emp_a1 - eff22).abs() / pd.concat([emp_a1, eff22], axis=1).max(axis=1).replace(0, np.nan)
    F(ecart > p["ecart_effectif_max"], "EFF-01", "A1.3 : " + fm(emp_a1) + " vs section B : " + fm(eff22))

    # ---------------- Non-réponse (-9) ----------------
    cols_e = [c for c in df.columns if re.match(r"^e_[BCD]\d", c) and "tot" not in c and re.search(r"_(2022|2023|2024)$", c)]
    cols_s = [c for c in df.columns if re.match(r"^s_[BCD]\d", c) and "tot" not in c and re.search(r"_(2022|2023|2024)$", c)]
    for masque_m, cols in ((edu, cols_e), (san, cols_s)):
        if cols:
            m = pd.concat([num(df, c, True) for c in cols], axis=1)
            part = (m == NA).sum(axis=1) / m.notna().sum(axis=1).replace(0, np.nan)
            F(masque_m & (part > p["part_nd_max"]), "NR-01", "Part de -9 : " + (part * 100).round(0).astype("Int64").astype(str) + " %")

    # ---------------- Contrôles par année ----------------
    for a in ANNEES:
        s = str(a)
        prod, ci, va = A[f"prod_{a}"], A[f"ci_{a}"], A[f"va_{a}"]
        ms, cot, eff, vol = A[f"ms_{a}"], A[f"cot_{a}"], A[f"eff_{a}"], A[f"vol_{a}"]
        inv, subv = A[f"inv_{a}"], A[f"subv_{a}"]

        F((prod > 0) & (eff == 0), "COH-01", "Production " + fm(prod) + " FCFA, effectif 0", s)
        F(((ms.fillna(0) + ci.fillna(0)) > 0) & (prod.fillna(0) == 0) & (vol.fillna(0) == 0) & (prod.notna() | vol.notna()),
          "COH-02", "Charges " + fm(ms.fillna(0) + ci.fillna(0)) + " FCFA, production et volume nuls", s)
        grav_va = pd.Series(np.where(va < 0, "Erreur", "Alerte"), index=df.index)
        F(prod.notna() & ci.notna() & (va <= 0), "COH-03", "Production " + fm(prod) + " - CI " + fm(ci) + " = " + fm(va), s, gravite=grav_va)
        coef = ci / prod.replace(0, np.nan)
        F((coef < p["coef_tech_min"]) | (coef > p["coef_tech_max"]), "COH-08",
          "Coefficient technique : " + (coef * 100).round(1).astype(str) + " % (CI " + fm(ci) + " / production " + fm(prod) + ")", s)
        F(ms.notna() & (cot > 0) & (ms <= cot), "COH-09", "Cotisations " + fm(cot) + " >= masse salariale " + fm(ms), s)
        F((ms > prod) & (prod > 0), "COH-04", "Masse salariale " + fm(ms) + " > production " + fm(prod), s)
        F(((prod > 0) & (prod < p["production_min"])) | (prod > p["production_max"]), "COH-05", "Production : " + fm(prod) + " FCFA", s)
        F((prod > 0) & (inv > p["invest_sur_prod_max"] * prod), "COH-06", "Investissements " + fm(inv) + " vs production " + fm(prod), s)

        # Financement externe (G)
        for yn, mt, lib in (("G4_1_sub", "G4_1_1", "Subvention"), ("G4_2_don", "G4_2_1", "Don"), ("G4_3_legs", "G4_3_1", "Legs")):
            rep, montant = txt(df, f"{yn}_{a}"), num(df, f"{mt}_{a}")
            F(((rep == "2") & (montant > 0)) | ((rep == "1") & (montant == 0)), "COH-07",
              lib + " : réponse " + rep.replace({"1": "Oui", "2": "Non"}) + ", montant " + fm(montant), s)

        # Ratios
        sal = ms / eff.replace(0, np.nan) / 12
        F((sal < p["salaire_mensuel_min"]) | (sal > p["salaire_mensuel_max"]), "RAT-01", "Salaire moyen mensuel : " + fm(sal) + " FCFA", s)
        taux = cot / ms.replace(0, np.nan)
        F((taux > p["cotisation_max"]) | ((ms > 0) & (cot == 0)), "RAT-02", "Cotisations " + fm(cot) + " / masse salariale " + fm(ms), s)

        m_ci, med_ci = atypiques(ci / prod, df, p["mad_k"], p["n_min_groupe"])
        F(m_ci, "RAT-03", "CI/production = " + (ci / prod).round(2).astype(str) + " (médiane des pairs " + med_ci.round(2).astype(str) + ")", s)
        m_pp, med_pp = atypiques(prod / eff.replace(0, np.nan), df, p["mad_k"], p["n_min_groupe"])
        F(m_pp, "RAT-04", "Production/personne = " + fm(prod / eff.replace(0, np.nan)) + " (pairs " + fm(med_pp) + ")", s)

        # ----- Éducation -----
        scol = somme(df, [f"e_C1_{i}_tot_{a}" for i in (1, 2, 3, 4)] + [f"e_C2_{i}_tot_{a}" for i in (1, 2, 3, 9)])
        F(edu & (vol > 0) & (scol.fillna(0) == 0), "EDU-01", "Élèves " + fm(vol) + ", scolarité 0", s)
        F(edu & (eff > 0) & (num(df, f"e_D1_1_tot_{a}") == 0), "EDU-02", "Personnel " + fm(eff) + ", masse salariale enseignants 0", s)
        fpe = scol / vol.replace(0, np.nan)
        m_f, med_f = atypiques(fpe.where(edu), df, p["mad_k"], p["n_min_groupe"])
        F(edu & m_f, "EDU-03", "Scolarité/élève : " + fm(fpe) + " FCFA (pairs " + fm(med_f) + ")", s)
        epp = vol / eff.replace(0, np.nan)
        F(edu & (epp > p["eleves_par_personnel_max"]), "EDU-04", "Élèves/personnel : " + epp.round(0).astype(str), s)

        # B (sexe) vs H (classes) et recettes vs élèves x prix
        niveaux = {
            "Préscolaire": ([f"e_B1_1_{x}_{a}" for x in "GF"], [(f"e_I1_{j}_{a}", f"e_J1_{j}_{a}") for j in (1, 2, 3)], [f"e_C1_1_tot_{a}"]),
            "Primaire": ([f"e_B1_2_{x}_{a}" for x in "GF"], [(f"e_I2_{j}_{a}", f"e_J2_{j}_{a}") for j in range(1, 7)], [f"e_C1_2_tot_{a}"]),
            "Secondaire 1": ([f"e_B1_3_{x}_{a}" for x in "GF"], [(f"e_I3_{j}_{a}", f"e_J3_{j}_{a}") for j in range(1, 5)], [f"e_C1_3_tot_{a}"]),
            "Secondaire 2": ([f"e_B1_4_{x}_{a}" for x in "GF"], [(f"e_I4_{j}_{a}", f"e_J4_{j}_{a}") for j in range(1, 4)], [f"e_C1_4_tot_{a}"]),
            "Supérieur": ([f"e_B1_5_{k}_{x}_{a}" for k in (1, 2, 3, 4) for x in "GF"],
                          [(f"e_I5_{j}_{a}", f"e_J5_{j}_{a}") for j in range(1, 6)],
                          [f"e_C2_{k}_tot_{a}" for k in (1, 2, 3, 9)]),
        }
        for nom, (cb, ch, cc) in niveaux.items():
            tot_b = somme(df, cb)
            tot_h = somme(df, [c[0] for c in ch])
            F(edu & tot_b.notna() & tot_h.notna() & (tot_b != tot_h), "EDU-05", nom + " : section B = " + fm(tot_b) + ", section H = " + fm(tot_h), s)
            theo = pd.concat([num(df, i) * num(df, j) for i, j in ch], axis=1).sum(axis=1, min_count=1)
            enc = somme(df, cc)
            r = enc / theo.replace(0, np.nan)
            F(edu & (theo > 0) & (enc > 0) & ((r < p["ratio_scolarite_min"]) | (r > p["ratio_scolarite_max"])),
              "EDU-06", nom + " : encaissé " + fm(enc) + " vs élèves x prix " + fm(theo), s)

        # ----- Santé -----
        F(san & (num(df, f"s_B3_1_{a}") > 0) & (num(df, f"s_D1_1_{a}") == 0), "SAN-02",
          "Personnel médical " + fm(num(df, f"s_B3_1_{a}")) + ", masse salariale médicale 0", s)
        paires = [(f"s_B1_{k}_{a}", f"s_C1_{k}_{a}", lib) for k, lib in ((1, "Consultations"), (2, "Accouchements"), (3, "Hospitalisations"), (4, "Chirurgie"))]
        paires += [(f"s_B1_5_{a}", f"s_C1_9_{a}", "Autres actes (B1.9)")]
        paires += [(f"s_B2_{k}_{a}", f"s_C2_{k}_{a}", lib) for k, lib in ((1, "Laboratoire"), (2, "Scanner"), (3, "Échographie"), (4, "Radiographie"), (9, "Autres examens"))]
        for cv, cr, lib in paires:
            v, r_ = num(df, cv), num(df, cr)
            F(san & (((v > 0) & (r_ == 0)) | ((r_ > 0) & (v == 0))), "SAN-01", lib + " : volume " + fm(v) + ", recette " + fm(r_) + " FCFA", s)
        rec_cons = num(df, f"s_C1_1_{a}") / num(df, f"s_B1_1_{a}").replace(0, np.nan)
        m_c, med_c = atypiques(rec_cons.where(san), df, p["mad_k"], p["n_min_groupe"])
        F(san & m_c, "SAN-03", "Recette/consultation : " + fm(rec_cons) + " FCFA (pairs " + fm(med_c) + ")", s)
        cpm = num(df, f"s_B1_1_{a}") / num(df, f"s_B3_1_{a}").replace(0, np.nan)
        F(san & (cpm > p["consult_par_medecin_max"]), "SAN-04", "Consultations / personnel médical : " + fm(cpm), s)

    # ---------------- Évolutions ----------------
    for a0, a1 in zip(ANNEES[:-1], ANNEES[1:]):
        for cle_, code in (("prod", "EVO-01"), ("ms", "EVO-02")):
            x0, x1 = A[f"{cle_}_{a0}"], A[f"{cle_}_{a1}"]
            r = x1 / x0.replace(0, np.nan)
            F((x0 > 0) & (x1 > 0) & ((r > p["variation_annuelle_max"]) | (r < 1 / p["variation_annuelle_max"])),
              code, f"{a0} : " + fm(x0) + f" → {a1} : " + fm(x1) + " (x" + r.round(2).astype(str) + ")", f"{a0}-{a1}")

    # ---------------- Assemblage ----------------
    meta_cols = {"id_questionnaire": "N° questionnaire", "module": "Module", "code_agent": "Agent",
                 "sup_nom": "Superviseur", "_etab": "Établissement", "_departement": "Département", "_id": "ID Kobo"}
    meta = pd.DataFrame({v: (df[k] if k in df.columns else "") for k, v in meta_cols.items()})
    meta["Module"] = meta["Module"].replace({"edu": "Éducation", "san": "Santé"})
    if not lignes:
        vide = pd.DataFrame(columns=["N° questionnaire", "Module", "Agent", "Superviseur", "Établissement", "Département",
                                     "ID Kobo", "Code", "Gravité", "Contrôle", "Année", "Détail"])
        return vide, A, df
    res = pd.DataFrame(lignes)
    res = meta.loc[res["_i"].values].reset_index(drop=True).join(
        res.rename(columns={"code": "Code", "gravite": "Gravité", "controle": "Contrôle", "annee": "Année", "detail": "Détail"}).drop(columns="_i"))
    res["_ordre"] = res["Gravité"].map({"Erreur": 0, "Alerte": 1, "Info": 2})
    res = res.sort_values(["_ordre", "N° questionnaire", "Code", "Année"]).drop(columns="_ordre").reset_index(drop=True)
    return res, A, df


def fiche(A: pd.DataFrame, i: int) -> pd.DataFrame:
    """Tableau année par année pour un établissement (index de ligne)."""
    noms = {"prod": "Production", "ci": "Consommation intermédiaire", "va": "Valeur ajoutée", "ms": "Masse salariale",
            "cot": "Cotisations sociales", "subv": "Subventions reçues", "inv": "Investissements",
            "eff": "Effectif du personnel", "vol": "Élèves / consultations"}
    return pd.DataFrame({str(a): {v: A.loc[i, f"{k}_{a}"] for k, v in noms.items()} for a in ANNEES})
