"""Génère donnees_test.xlsx (données fictives avec anomalies injectées) pour essayer l'application."""
import numpy as np, pandas as pd
import controles as ct
rng = np.random.default_rng(1)
rows = []
for n in range(60):
    mod = "edu" if n % 2 == 0 else "san"
    r = {"module": mod, "code_agent": f"0{1 + n % 3}1{n % 3:02d}"[:5].ljust(5, "0"), "id_questionnaire": f"Q{n:04d}",
         "A1_1_1": "Resp", "A1_1_2": f"Etab {n}", "A1_2_1": str(1 + n % 12), "NIU": f"M{n:016d}", "niu_dispo": "1",
         "etab_id": f"E{n}", "A1_3_2_edu": "11", "A1_3_2_san": "1", "A1_3_3": 2010, "A1_3_4_perm": 10,
         "A1_3_4_temp": 2, "date_entretien": "2026-12-01", "start": "2026-12-01T09:00:00Z", "end": "2026-12-01T10:00:00Z",
         "sup_nom": "Superviseur " + str(n % 3)}
    for a in ct.ANNEES:
        f = 1 + 0.1 * (a - 2022)
        prod = rng.uniform(40e6, 90e6) * f
        if mod == "edu":
            r[f"e_tot_ens_{a}"] = 12; r[f"e_tot_eleves_{a}"] = 300
            r[f"e_C1_2_tot_{a}"] = prod
            r[f"e_D1_1_tot_{a}"] = prod * 0.35; r[f"e_D1_2_tot_{a}"] = prod * 0.05
            r[f"e_D2_1_tot_{a}"] = prod * 0.05
            r[f"e_D3_1_tot_{a}"] = prod * 0.08; r[f"e_D4_1_tot_{a}"] = prod * 0.05
            for j in range(1, 7): r[f"e_I2_{j}_{a}"] = 50; r[f"e_J2_{j}_{a}"] = prod / 300
            r[f"e_B1_2_G_{a}"] = 150; r[f"e_B1_2_F_{a}"] = 150
        else:
            r[f"s_B3_1_{a}"] = 6; r[f"s_B3_2_{a}"] = 4; r[f"s_B1_1_{a}"] = 3000
            r[f"s_C1_1_{a}"] = prod
            r[f"s_D1_1_{a}"] = prod * 0.3; r[f"s_D1_2_{a}"] = prod * 0.05; r[f"s_D2_1_{a}"] = prod * 0.05
            r[f"s_D3_1_{a}"] = prod * 0.1; r[f"s_D3_6_{a}"] = prod * 0.15
    rows.append(r)
df = pd.DataFrame(rows)
# anomalies injectées
df.loc[2, "e_D3_1_tot_2023"] = 9e9             # CI >> production (VA négative)
df.loc[3, "s_C1_1_2022"] = 0                   # consultations sans recette
df.loc[5, "id_questionnaire"] = "Q0004"        # doublon
df.loc[7, "code_agent"] = "12"                 # code agent invalide
df.loc[8, "e_C1_2_tot_2024"] = 500             # erreur d'unité
df.loc[9, "date_entretien"] = "2030-01-01"     # date future
df.loc[10, "e_I2_1_2022"] = 80                 # B ≠ H
df.loc[11, "s_D1_1_2023"] = 0                  # personnel médical sans salaire
df.to_excel("donnees_test.xlsx", index=False)
print("donnees_test.xlsx créé :", df.shape)
