"""
export.py - Construction des bases téléchargeables (brute et traitée), par module.
"""
from __future__ import annotations

import io
import re

import numpy as np
import pandas as pd

import controles as ct

# Colonnes techniques de Kobo, sans intérêt pour l'analyse
_TECH_PREFIXES = ("_", "meta/")
_TECH_EXACT = {"formhub/uuid", "meta/instanceID", "meta/rootUuid", "__version__"}


def _est_technique(c: str) -> bool:
    return c in _TECH_EXACT or c.startswith("_") and c not in ("_id", "_submission_time")


def _nettoyer_colonnes_vides(df: pd.DataFrame) -> pd.DataFrame:
    """Retire les colonnes entièrement vides : un module n'a pas les questions de l'autre."""
    vide = df.isna() | (df.astype(str).apply(lambda s: s.str.strip()) == "")
    return df.loc[:, ~vide.all(axis=0)]


def _en_nombres(df: pd.DataFrame) -> pd.DataFrame:
    """Convertit en nombres toutes les colonnes qui ne contiennent que des nombres (Kobo livre tout en texte)."""
    out = df.copy()
    for c in out.columns:
        if out[c].dtype == object or str(out[c].dtype).startswith("str"):
            conv = pd.to_numeric(out[c].replace("", np.nan), errors="coerce")
            if conv.notna().sum() == out[c].replace("", np.nan).notna().sum() and conv.notna().any():
                out[c] = conv
    return out


def colonnes_calculees(dfp: pd.DataFrame, A: pd.DataFrame, anom: pd.DataFrame) -> pd.DataFrame:
    """Indicateurs comptables et contrôle qualité, une ligne par questionnaire (même index que dfp)."""
    C = pd.DataFrame(index=dfp.index)
    for a in ct.ANNEES:
        C[f"production_{a}"] = A[f"prod_{a}"]
        C[f"consommation_intermediaire_{a}"] = A[f"ci_{a}"]
        C[f"valeur_ajoutee_{a}"] = A[f"va_{a}"]
        C[f"coefficient_technique_{a}"] = (A[f"ci_{a}"] / A[f"prod_{a}"].where(A[f"prod_{a}"] != 0)).round(4)
        C[f"masse_salariale_{a}"] = A[f"ms_{a}"]
        C[f"cotisations_sociales_{a}"] = A[f"cot_{a}"]
        C[f"effectif_personnel_{a}"] = A[f"eff_{a}"]
    qid = dfp["id_questionnaire"].astype(str) if "id_questionnaire" in dfp.columns else pd.Series("", index=dfp.index)
    if len(anom):
        a_ = anom.assign(_q=anom["N° questionnaire"].astype(str))
        n_err = a_[a_["Gravité"] == "Erreur"].groupby("_q").size()
        n_ale = a_[a_["Gravité"] == "Alerte"].groupby("_q").size()
        n_tot = a_.groupby("_q").size()
        codes = a_.groupby("_q")["Code"].agg(lambda s: ", ".join(sorted(set(s))))
    else:
        n_err = n_ale = n_tot = codes = pd.Series(dtype=object)
    C["nb_anomalies"] = qid.map(n_tot).fillna(0).astype(int)
    C["nb_erreurs"] = qid.map(n_err).fillna(0).astype(int)
    C["nb_alertes"] = qid.map(n_ale).fillna(0).astype(int)
    C["codes_anomalies"] = qid.map(codes).fillna("")
    C["statut_qualite"] = np.where(C["nb_erreurs"] > 0, "À corriger", np.where(C["nb_alertes"] > 0, "À vérifier", "Conforme"))
    return C


def preparer_bases(df_brut: pd.DataFrame, dfp: pd.DataFrame, A: pd.DataFrame, anom: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Retourne quatre bases : brute / traitée x éducation / santé."""
    brut = ct.normaliser_colonnes(df_brut).reset_index(drop=True)
    brut = brut[[c for c in brut.columns if not _est_technique(c)]]
    C = colonnes_calculees(dfp, A, anom)
    traitee = pd.concat([brut.reset_index(drop=True), C.reset_index(drop=True)], axis=1)
    traitee = _en_nombres(traitee)
    resultat = {}
    for code, nom in (("edu", "Education"), ("san", "Sante")):
        masque = (dfp["module"] == code).values
        resultat[f"brute_{nom}"] = _nettoyer_colonnes_vides(brut.loc[masque])
        resultat[f"traitee_{nom}"] = _nettoyer_colonnes_vides(traitee.loc[masque])
    return resultat


def vers_excel(feuilles: dict[str, pd.DataFrame]) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for nom, d in feuilles.items():
            d.to_excel(w, sheet_name=re.sub(r"[\\/*?:\[\]]", "_", nom)[:31], index=False)
    return buf.getvalue()


def vers_csv(d: pd.DataFrame) -> bytes:
    """CSV avec BOM UTF-8 et séparateur point-virgule : s'ouvre correctement dans Excel en français."""
    return d.to_csv(index=False, sep=";", decimal=",", encoding="utf-8-sig").encode("utf-8-sig")
