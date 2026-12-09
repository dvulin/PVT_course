# pvtfunctions/fluid.py
import pandas as pd


class Fluid:
    """Višekomponentni fluid: sastav (zi) i svojstva komponenata (Mw, Pc, Tc, Accf).

    Podaci se drže u pandas tablici (DataFrame) čiji je indeks ime komponente,
    isto kao u worksheetu "pandas_input":

        i | zi | Mw [g/mol] | Pc [bar] | Tc [K] | Accf [-]
    """

    # Atribut klase: zajednički svim fluidima (popis obaveznih stupaca).
    REQUIRED_COLUMNS = ("zi", "Mw", "Pc", "Tc", "Accf")

    def __init__(self, table: pd.DataFrame | None = None, name: str = "fluid"):
        """Stvara fluid iz tablice. Ako stupac 'i' postoji, postaje indeks.

        Bez tablice -> prazan fluid (0 komponenata) u koji se komponente
        dodaju s add_component() ili add_component_coolprop():

            fluid = Fluid(name="moj fluid")
        """
        if table is None:                        # prazan fluid
            table = pd.DataFrame(columns=self.REQUIRED_COLUMNS, dtype=float)
            table.index.name = "i"
        table = table.copy()                     # ne mijenjamo originalnu tablicu
        if "i" in table.columns:
            table = table.set_index("i")

        missing = [c for c in self.REQUIRED_COLUMNS if c not in table.columns]
        if missing:
            raise ValueError(f"U tablici nedostaju stupci: {missing}")

        # Atributi objekta (instance): svaki fluid ima svoje ime i svoju tablicu.
        self.name = name
        self.table = table

    # ------------------------------------------------------------------
    # Alternativni "konstruktori" (classmethod)
    # ------------------------------------------------------------------
    @classmethod
    def from_excel(cls, path, sheet_name: str = "pandas_input", name: str | None = None):
        """Učitava fluid iz Excel worksheeta (stupci: i, zi, Mw, Pc, Tc, Accf)."""
        table = pd.read_excel(path, sheet_name=sheet_name)
        return cls(table, name=name or sheet_name)

    @classmethod
    def from_csv(cls, path, name: str | None = None):
        """Učitava fluid iz CSV datoteke s istim stupcima kao worksheet."""
        table = pd.read_csv(path)
        return cls(table, name=name or str(path))

    @classmethod
    def from_coolprop(cls, composition: dict, name: str = "fluid",
                      normalize: bool = True) -> "Fluid":
        """Fluid iz rječnika {kratica: zi}; Mw, Pc, Tc i Accf uzima iz CoolPropa.

            fluid = Fluid.from_coolprop({"C1": 0.85, "C2": 0.10, "C3": 0.05})

        Kratice su ključevi rječnika PVT_COMPONENTS (npr. "iC4", "nC6", "CO2").
        normalize=True -> zbroj zi se svodi na 1.
        """
        fluid = cls(name=name)
        for component, zi in composition.items():
            fluid = fluid.add_component_coolprop(component, zi)
        return fluid.normalized() if normalize else fluid

    # ------------------------------------------------------------------
    # Svojstva (property): čitaju se kao atribut, bez zagrada -> fluid.z
    # ------------------------------------------------------------------
    @property
    def components(self) -> list[str]:
        """Imena komponenata."""
        return list(self.table.index)

    @property
    def z(self) -> pd.Series:
        """Molni udjeli komponenata u ukupnom (wellstream) sastavu, zi [-]."""
        return self.table["zi"]

    @property
    def Mw(self) -> pd.Series:
        """Molarne mase komponenata [g/mol]."""
        return self.table["Mw"]

    @property
    def Pc(self) -> pd.Series:
        """Kritični tlakovi komponenata [bar]."""
        return self.table["Pc"]

    @property
    def Tc(self) -> pd.Series:
        """Kritične temperature komponenata [K]."""
        return self.table["Tc"]

    @property
    def omega(self) -> pd.Series:
        """Acentrični faktori komponenata [-]."""
        return self.table["Accf"]

    # ------------------------------------------------------------------
    # Metode objekta
    # ------------------------------------------------------------------
    def sum_z(self) -> float:
        """Zbroj molnih udjela (treba biti 1)."""
        return float(self.z.sum())

    def is_normalized(self, tol: float = 1e-6) -> bool:
        """True ako je zbroj zi jednak 1 unutar tolerancije."""
        return abs(self.sum_z() - 1.0) < tol

    def normalized(self) -> "Fluid":
        """Vraća NOVI fluid u kojem su zi podijeljeni sa sumom (zbroj = 1)."""
        table = self.table.copy()
        table["zi"] = table["zi"] / table["zi"].sum()
        return Fluid(table, name=self.name)

    # ------------------------------------------------------------------
    # Dodavanje nove komponente u smjesu (09.12.2026.)
    # ------------------------------------------------------------------
    def add_component(self, name: str, zi: float, Mw: float, Pc: float,
                      Tc: float, Accf: float) -> "Fluid":
        """Vraća NOVI fluid s dodanom komponentom; stari fluid ostaje nepromijenjen.

        name  - ime komponente (postaje indeks tablice, npr. "H2S")
        zi    - molni udio u wellstream sastavu [-]
        Mw    - molarna masa [g/mol]
        Pc    - kritični tlak [bar]
        Tc    - kritična temperatura [K]
        Accf  - acentrični faktor [-]

        Nakon dodavanja zbroj zi više nije 1, pa najčešće slijedi .normalized().
        """
        if name in self.table.index:
            raise ValueError(f"Komponenta {name!r} već postoji u fluidu {self.name!r}.")

        new_row = pd.DataFrame(
            {"zi": [zi], "Mw": [Mw], "Pc": [Pc], "Tc": [Tc], "Accf": [Accf]},
            index=[name],
        )
        table = pd.concat([self.table, new_row])   # novi redak na kraj tablice
        table.index.name = self.table.index.name   # zadrži ime indeksa ("i")
        return Fluid(table, name=self.name)

    @staticmethod
    def coolprop_properties(name: str) -> dict:
        """Mw [g/mol], Pc [bar], Tc [K] i Accf [-] čiste komponente iz CoolPropa.

        Kratica (npr. "H2S", "C1") se prevodi u CoolProp ime preko rječnika
        PVT_COMPONENTS; ako je nema u rječniku, ime se predaje CoolPropu kakvo jest.
        """
        import CoolProp.CoolProp as CP              # import tek kad zatreba
        from pvtfunctions.pvt_components import PVT_COMPONENTS

        cp_name = PVT_COMPONENTS.get(name, name)
        return {
            "Mw": CP.PropsSI("molar_mass", cp_name) * 1000,   # kg/mol -> g/mol
            "Pc": CP.PropsSI("Pcrit", cp_name) / 1e5,         # Pa -> bar
            "Tc": CP.PropsSI("Tcrit", cp_name),               # K
            "Accf": CP.PropsSI("acentric", cp_name),          # -
        }

    def add_component_coolprop(self, name: str, zi: float) -> "Fluid":
        """Kao add_component(), ali Mw, Pc, Tc i Accf uzima iz CoolPropa."""
        return self.add_component(name, zi, **self.coolprop_properties(name))

    def molar_mass(self) -> float:
        """Prividna molarna masa smjese Ma = sum(zi * Mwi) [g/mol]."""
        return float((self.z * self.Mw).sum())

    def __len__(self) -> int:
        """len(fluid) -> broj komponenata."""
        return len(self.table)

    def __repr__(self) -> str:
        """Tekst koji se ispisuje kad napišemo print(fluid) ili samo fluid u konzoli."""
        return f"Fluid(name={self.name!r}, komponente={len(self)}, sum(zi)={self.sum_z():.4f})"
