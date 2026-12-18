
#include "DQM/inc/DqmMetrics.hh"
#include "TH1D.h"
#include "TF1.h"
#include <iomanip>
#include <iostream>

int mu2e::DqmMetrics::stm(TDirectory& dir){
  TH1D* hh;

  hh = (TH1D*)dir.Get("Ver");
  addMean(hh,"stm", "gen", "version",20,0);

  hh = (TH1D*)dir.Get("RawADCHPGe");
  addMean(hh,"stm","digi","meanADCHPGe",20,2);
  addRMS(hh,"stm","digi", "rmsADCHPGe", 20,2);

  hh = (TH1D*)dir.Get("RawADCLaBr");
  addMean(hh,"stm","digi","meanADCLaBr",20,2);
  addRMS(hh,"stm","digi", "rmsADCLaBr", 20,2);

  // 662 KeV testing
  hh = (TH1D*)dir.Get("PHSpectrumHPGe662");
  if (hh) {
    if (auto* fit = hh->GetFunction("hpge662Gaussian")) {
      const double mu = fit->GetParameter(1);
      const double muErr = fit->GetParError(1);

      const double sigm = fit->GetParameter(2);
      const double sigmErr = fit->GetParError(2);
      const double chi2 = fit->GetChisquare();
      const int NDF = fit->GetNDF();

      // Extract
      if (NDF > 0) {
        const double fitParam = chi2 / NDF;
        addVar("stm", "calib","662peakChi2NDF", fitParam,0.0,cOK,2);
      }

      addVar("stm","calib","662peakMu",mu, muErr,cOK,2);
      addVar("stm","calib","662peakSig",sigm, sigmErr,cOK,2);
    }
  }
  
  return 0;
}
