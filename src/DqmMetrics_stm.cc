
#include "DQM/inc/DqmMetrics.hh"
#include "TDirectory.h"
#include "TH1D.h"
#include "TF1.h"
#include <cmath>
#include <string>

int mu2e::DqmMetrics::stm(TDirectory& dir){
  // Update version history 
  addMean(dynamic_cast<TH1D*>(dir.Get("Ver")),"stm", "gen", "version",20,0);

  // first is the index of the peaks amplitude; mean and width follow
  auto addPeak = [&](const char* histName, const char* fitName, const std::string& base,
                     bool isBaseline = false, const std::string& peak = "", int first = 0) {
    constexpr int minStats = 100; // value of varibale available at compile time
    auto* hist = dynamic_cast<TH1D*>(dir.Get(histName)); // Get hist
    TF1* fit = hist ? hist->GetFunction(fitName) : nullptr;
    int code = cOK; // Assume 

    // cOk     -> ok
    // cmissig -> missing
    // cstat   -> not enough stats 
    // cerror  -> error
    
    const double amplitude = fit ? fit->GetParameter(first) : 0.0;
    const double uncertainty = fit ? fit->GetParError(first): 0.0;

    if (!hist) {
      code = cmiss;
    } else if (hist->Integral() < minStats) {
      code = cstat; // less stats than expected
    } else if (!fit || fit->TestBit(TF1::kNotDraw) || fit->GetNDF() <= 0) {
      code = cerror; // no stored fit functions and no hidden fit
    } else if (!std::isfinite(amplitude) || !std::isfinite(uncertainty) || uncertainty <= 0.0) {
      code = cerror; // ensure that parameters extracted are numbers and uncertainty is not zero
    } else if (fit->GetParameter(first) < 3 * fit->GetParError(first)) {
      code = cstat; // require the fitted amp to be at least 3 std above zero
    }  
    
    const bool ok = (code == cOK); // ok is true/false
    auto add = [&](const std::string& name, double value, double error){ 
      addVar("stm","calib",name.c_str(),value,error,code,4);
    };

    // Naming convention for ADC distribution 
    const std::string tag = isBaseline ? "Baseline" : "";

    add(base + tag + "Mean" + peak, ok ? fit->GetParameter(first + 1) : 0.0, ok ? fit->GetParError(first + 1) : 0.0);
    add(base + tag + "Sigma" + peak, ok ? std::abs(fit->GetParameter(first + 2)) : 0.0, ok ? fit->GetParError(first + 2) : 0.0);
    if (first == 0) {
      add(base + "Chi2NDF", ok && fit->GetNDF() > 0 ? fit->GetChisquare() / fit->GetNDF() : 0.0, 0.0);
    }
  };

  addPeak("RawADCHPGe", "hpgeRawBaseline", "hpgeRaw", true);
  addPeak("RawADCLaBr", "labrBaseLineCore", "labrRaw", true);
  addPeak("PHSpectrumHPGe662", "hpge662Gaussian", "hpge662");
  addPeak("PHSpectrumLaBr344", "labr344Peak", "labr344");
  addPeak("PHSpectrumLaBr138", "labr138doublet", "labrDoublet",false, "1", 0);
  addPeak("PHSpectrumLaBr138", "labr138doublet", "labrDoublet",false, "2", 3);
  return 0;
}
