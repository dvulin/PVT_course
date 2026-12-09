# pvtfunctions/rachford_rice.py
import pandas as pd

from pvtfunctions.fluid import Fluid
from pvtfunctions.k_values import WilsonK


class RachfordRice:
    """Rachford-Riceova jednadžba (1952.) za flash proračun dvofaznog sustava.

    Za zadani sastav zi i ravnotežne omjere Ki traži se udio plinske faze Fv za koji je

        h(Fv) = sum_i  zi * (Ki - 1) / (1 + Fv * (Ki - 1))  = 0

    Muskat i McDowell (1949.) uvode koeficijent ci = 1 / (Ki - 1) pa je ista jednadžba

        h(Fv) = sum_i  zi / (Fv + ci)  = 0

    ci se izračuna JEDNOM (u __init__), a u svakoj iteraciji za svaku komponentu
    ostaju samo jedno zbrajanje i jedno dijeljenje (manje računskih operacija).

    Nakon toga sastavi faza su:
        xi = zi / (1 + Fv * (Ki - 1))      (kapljevina)
        yi = Ki * xi                       (plin)

    U Excelu ("01-RR") se Fv pogađa ručno dok h(Fv) ne postane 0; ovdje to radi
    metoda solve() Newton-Raphsonovom metodom.
    """

    def __init__(self, z: pd.Series, K: pd.Series):
        """z i K su pandas Series s istim indeksom (imena komponenata)."""
        if not z.index.equals(K.index):
            raise ValueError("z i K moraju imati iste komponente istim redom.")
        self.z = z
        self.K = K
        # Muskat-McDowell koeficijent: računa se samo jednom, prije iteracija.
        # (Ki = 1 daje ci = inf, pa je zi/(Fv+ci) = 0 - točno kao u izvornom obliku.)
        self.c = (1.0 / (K - 1)).rename("ci")
        # Rezultati - popunjavaju se tek kad pozovemo solve()
        self.Fv = None
        self.iterations = 0

    @classmethod
    def from_fluid(cls, fluid: Fluid, p_bar: float, T_K: float) -> "RachfordRice":
        """Stvara RR problem za Fluid pri (p, T), uz Ki iz Wilsonove korelacije."""
        K = WilsonK.for_fluid(fluid, p_bar, T_K)
        return cls(fluid.z, K)

    # ------------------------------------------------------------------
    # Funkcija h(Fv) i njena derivacija
    # ------------------------------------------------------------------
    def h_i(self, Fv: float) -> pd.Series:
        """Doprinos svake komponente (Muskat-McDowell): hi = zi / (Fv + ci)."""
        return (self.z / (Fv + self.c)).rename("hi")

    def h_i_rachford_rice(self, Fv: float) -> pd.Series:
        """Isti hi u izvornom obliku: zi*(Ki-1) / (1 + Fv*(Ki-1)) - samo za usporedbu."""
        return (self.z * (self.K - 1) / (1 + Fv * (self.K - 1))).rename("hi")

    def h(self, Fv: float) -> float:
        """Rachford-Riceova funkcija h(Fv) = sum(hi). Rješenje je h(Fv) = 0."""
        return float(self.h_i(Fv).sum())

    def dh(self, Fv: float) -> float:
        """Derivacija dh/dFv = -sum( zi / (Fv + ci)^2 ) (uvijek < 0)."""
        return float(-(self.z / (Fv + self.c) ** 2).sum())

    def phase_state(self) -> str:
        """Provjera ima li uopće dvije faze pri ovim Ki.

        h(Fv) monotono pada, pa:
          h(0) <= 0  -> sustav je kapljevina (tlak iznad točke vrenja)
          h(1) >= 0  -> sustav je plin (tlak ispod točke rosišta)
          inače      -> dvofazno područje, 0 < Fv < 1
        """
        if self.h(0.0) <= 0:
            return "kapljevina"
        if self.h(1.0) >= 0:
            return "plin"
        return "dvofazno"

    # ------------------------------------------------------------------
    # Rješavanje
    # ------------------------------------------------------------------
    def solve(self, Fv0: float = 0.5, tol: float = 1e-12, max_iter: int = 100) -> float:
        """Rješava h(Fv) = 0 Newton-Raphsonom: Fv_novi = Fv - h(Fv) / h'(Fv).

        Ako bi Newtonov korak izašao iz intervala u kojem je rješenje, umjesto
        njega se uzima polovica intervala (bisekcija) - tako je metoda sigurna.
        """
        state = self.phase_state()
        if state == "kapljevina":
            self.Fv, self.iterations = 0.0, 0
            return self.Fv
        if state == "plin":
            self.Fv, self.iterations = 1.0, 0
            return self.Fv

        low, high = 0.0, 1.0          # rješenje je sigurno između 0 i 1
        Fv = Fv0
        for iteration in range(1, max_iter + 1):
            h = self.h(Fv)
            if abs(h) < tol:
                break
            # h pada s Fv: ako je h > 0, rješenje je desno od Fv, inače lijevo
            if h > 0:
                low = Fv
            else:
                high = Fv
            Fv_new = Fv - h / self.dh(Fv)        # Newtonov korak
            if not (low < Fv_new < high):        # izašli smo iz intervala
                Fv_new = 0.5 * (low + high)      # -> bisekcija
            Fv = Fv_new
        else:
            raise RuntimeError(f"RR nije konvergirao u {max_iter} iteracija.")

        self.Fv = Fv
        self.iterations = iteration
        return Fv

    def _require_solution(self) -> float:
        """Pomoćna (interna) metoda: ako solve() još nije pozvan, pozovi ga."""
        if self.Fv is None:
            self.solve()
        return self.Fv

    # ------------------------------------------------------------------
    # Sastavi faza i rezultati
    # ------------------------------------------------------------------
    @property
    def Fl(self) -> float:
        """Udio kapljevine Fl = 1 - Fv [-]."""
        return 1.0 - self._require_solution()

    @property
    def x(self) -> pd.Series:
        """Sastav kapljevite faze xi = zi / (1 + Fv*(Ki-1))."""
        Fv = self._require_solution()
        return (self.z / (1 + Fv * (self.K - 1))).rename("xi")

    @property
    def y(self) -> pd.Series:
        """Sastav plinske faze yi = Ki * xi."""
        return (self.K * self.x).rename("yi")

    def results(self) -> pd.DataFrame:
        """Tablica kao u Excelu: zi, Ki, ci, hi, xi, yi i provjera zi = Fl*xi + Fv*yi."""
        Fv = self._require_solution()
        table = pd.DataFrame({
            "zi": self.z,
            "Ki": self.K,
            "ci": self.c,
            "hi": self.h_i(Fv),
            "xi": self.x,
            "yi": self.y,
        })
        table["zi (provjera)"] = (1 - Fv) * table["xi"] + Fv * table["yi"]
        return table

    def __repr__(self) -> str:
        status = "nije riješeno" if self.Fv is None else f"Fv={self.Fv:.6f}"
        return f"RachfordRice(komponente={len(self.z)}, {status})"


class Separator:
    """Separator pri zadanom tlaku i temperaturi u kojem se fluid razdvaja na plin i kapljevinu."""

    def __init__(self, p_bar: float, T_K: float, name: str = "separator"):
        self.p_bar = p_bar
        self.T_K = T_K
        self.name = name

    def flash(self, fluid: Fluid) -> RachfordRice:
        """Flash proračun: Ki (Wilson) + rješenje RR jednadžbe za zadani fluid."""
        rr = RachfordRice.from_fluid(fluid, self.p_bar, self.T_K)
        rr.solve()
        return rr

    def __repr__(self) -> str:
        return f"Separator(name={self.name!r}, p={self.p_bar} bar, T={self.T_K} K)"
