//
// Analyzer module producing DQM histograms for STM subsystem
//
//

// Includes
#include "art/Framework/Core/EDAnalyzer.h"
#include "art/Framework/Core/ModuleMacros.h"
#include "art/Framework/Principal/Event.h"
#include "art_root_io/TFileService.h"

#include "Offline/RecoDataProducts/inc/STMWaveformDigi.hh"
#include "Offline/RecoDataProducts/inc/STMFragmentSummary.hh"
#include "Offline/DataProducts/inc/STMChannel.hh"
#include "Offline/Mu2eUtilities/inc/STMUtils.hh"
#include "Offline/ProditionsService/inc/ProditionsHandle.hh"
#include "Offline/RecoDataProducts/inc/STMPHDigi.hh"
#include "Offline/STMConditions/inc/STMEnergyCalib.hh"

#include "TH2D.h"
#include "TH1D.h"
#include "TF1.h"
#include "TFitResult.h"
#include "TPaveText.h"
#include "TString.h"
#include "TGaxis.h"
#include <string>
#include <vector>

namespace mu2e
{

class DqmStm : public art::EDAnalyzer
{
 public:
  struct Config
  {
    using Name = fhicl::Name;
    using Comment = fhicl::Comment;
    //For now using explciit tags
    fhicl::Atom<art::InputTag> rawHPGeTag{Name("rawHPGeTag"), Comment("STMWaveform rawHPGe Collection"), art::InputTag()};
    fhicl::Atom<art::InputTag> rawLaBrTag{Name("rawLaBrTag"), Comment("STMWaveform rawLaBr Collection"), art::InputTag()};
    fhicl::Atom<art::InputTag> zsHPGeTag{Name("zsHPGeTag"), Comment("STMWaveform zsHPGe Collection"), art::InputTag()};
    fhicl::Atom<art::InputTag> zsLaBrTag{Name("zsLaBrTag"), Comment("STMWaveform zsLaBr Collection"), art::InputTag()};
    fhicl::Atom<art::InputTag> phHPGeTag{Name("phHPGeTag"), Comment("STMDigi phHPge Collection"), art::InputTag()};
    fhicl::Atom<art::InputTag> phLaBrTag{Name("phLaBrTag"), Comment("STMDigi phLaBr Collection"), art::InputTag()};
    fhicl::Atom<art::InputTag> HPGefragSummaryTag{Name("HPGefragSummaryTag"), Comment("STM HPGe fragment summary collection"), art::InputTag()};
    fhicl::Atom<art::InputTag> LaBrfragSummaryTag{Name("LaBrfragSummaryTag"), Comment("STM LaBr fragment summary collection"), art::InputTag()};
    fhicl::Atom<double>        HPGeSlope{Name("HPGeSlope"), Comment("HPGe Calibration Slope")};
    fhicl::Atom<double>        HPGeIntercept{Name("HPGeIntercept"), Comment("HPGe Calibration Intercept")};
    fhicl::Atom<double>        LaBrSlope{Name("LaBrSlope"), Comment("LaBr Calibration Slope")};
    fhicl::Atom<double>        LaBrIntercept{Name("LaBrIntercept"), Comment("LaBr Calibration Intercept")}; 
  };
  typedef art::EDAnalyzer::Table<Config> Parameters;

  explicit DqmStm(const Parameters& conf);
  virtual ~DqmStm() {}

  virtual void beginJob();
  virtual void endJob();
  virtual void analyze(const art::Event& e);

private:
  Config _conf;
  // Initialize Histograms
  // ---------------------

  // Version Number
  TH1D* _hVer{};

  // Unpacking Related Histograms
  TH1D* _hNContainerFragsHPGe{};
  TH1D* _hNTotalInnerFragsHPGe{};
  TH1D* _hNContainerFragsLaBr{};
  TH1D* _hNTotalInnerFragsLaBr{};
  
  // Summary status 
  TH2D* _fragStatusHPGe{};
  TH2D* _fragStatusLaBr{};

  // Raw Waveforms 
  TH1D* _rawDigisPerEwtHPGe{};
  TH1D* _rawDigisPerEwtLaBr{};
  TH1D* _rawADCHPGe{};
  TH1D* _rawADCLaBr{};

  // ZS Waveforms (in dev)
  TH1D* _zsDigisPerEwtHPGe{};
  TH1D* _zsDigisPerEwtLaBr{};
  TH1D* _zsADCHPGe{};
  TH1D* _zsADCLaBr{};

  // PH-Spectra 
  TH1D* _phDigisPerEwtHPGe{};
  TH1D* _phDigisPerEwtLaBr{};
  TH1D* _phSpectrumHPGe{};
  TH1D* _phSpectrumLaBr{};

  // Source dependent plots
  TH1D* _ph344HPGe{};
  TH1D* _ph662HPGe{};

  TH1D* _ph662LaBr{};
  TH1D* _ph344LaBr{};
  TH1D* _ph138La{}; // This should always be present, regardless of source

  // TODO: Implement Beam On Monitoring
  // TODO: Implement subrun-level monitoring

  // Helper Functions Def.
  // ---------------------

  // Fragment Helpers
  void configureFragmentStatus(TH2D* hist);
  void fillFragmentStatus(TH2D* hist, const STMFragmentSummary& summary);

  // Raw Waveform Helpers
  void fitHPGeCrystalBall();
  void fitLaBrGaussian();

  // Pulse-Height Helpers
  void zoomIntoExpectedPeak(TH1D& plot, const TH1D& phSpectrum, double energyPeak, double slope, double intercept, double expResolution);
  void zoomInto138LaPeaks(double slope, double intercept, double expResolution);

  void fitHPGe662();
  void fitLaBr344();
  void fitLaBrDoublePeak();

  // Extra
  void addEnergyAxis(TH1D& hist, double slope, double intercept);

};

// Configures fcl to local variables
// ---------------------------------
DqmStm::DqmStm(const Parameters& conf) : art::EDAnalyzer(conf), _conf(conf()) {
  mayConsume<STMPHDigiCollectionMap>(_conf.phHPGeTag());
  mayConsume<STMPHDigiCollectionMap>(_conf.phLaBrTag());

  mayConsume<STMWaveformDigiCollectionMap>(_conf.rawHPGeTag());
  mayConsume<STMWaveformDigiCollectionMap>(_conf.rawLaBrTag());

  mayConsume<STMWaveformDigiCollectionMap>(_conf.zsHPGeTag());
  mayConsume<STMWaveformDigiCollectionMap>(_conf.zsLaBrTag());
  
  mayConsume<STMFragmentSummaryCollection>(_conf.HPGefragSummaryTag());
  mayConsume<STMFragmentSummaryCollection>(_conf.LaBrfragSummaryTag());
}

// Can these functions go in another file?
// Helper functions
// ----------------
void DqmStm::configureFragmentStatus(TH2D* hist) {
    // X axis: fragment status
    hist->GetXaxis()->SetBinLabel(1, "Good");
    hist->GetXaxis()->SetBinLabel(2, "Zero"); 
    hist->GetXaxis()->SetBinLabel(3, "Empty"); 

    // Y axis: STM data stage
    hist->GetYaxis()->SetBinLabel(1, "Raw");
    hist->GetYaxis()->SetBinLabel(2, "ZS");
    hist->GetYaxis()->SetBinLabel(3, "PH");

    hist->GetZaxis()->SetTitle("Fragment Count");
    // "Entries" is not especially useful for a histogram filled
    // using fragment counts as weights
    hist->SetStats(false);
    hist->SetOption("COLZ TEXT");

    // Add another one of these later on 
}

void DqmStm::fillFragmentStatus(TH2D* hist, const STMFragmentSummary& summary) {
    // Raw
    hist->Fill(1, 1, summary.nGoodRawFrags());
    hist->Fill(2, 1, summary.nZeroRawFrags());
    hist->Fill(3, 1, summary.nEmptyRawFrags());

    // ZS
    hist->Fill(1, 2, summary.nGoodZSFrags());
    hist->Fill(2, 2, summary.nZeroZSFrags());
    hist->Fill(3, 2, summary.nEmptyZSFrags());

    // PH
    hist->Fill(1, 3, summary.nGoodPHFrags());
    hist->Fill(2, 3, summary.nZeroPHFrags());
    hist->Fill(3, 3, summary.nEmptyPHFrags());
}

void DqmStm::addEnergyAxis(TH1D& hist, double slope, double intercept) {
    // Get high and low bin from hist
    auto* axis = hist.GetXaxis();
    const double adcLow = axis->GetBinLowEdge(axis->GetFirst());
    const double adcHigh = axis->GetBinUpEdge(axis->GetLast());

    // Turn ADC to energy
    const double energyLow = slope * adcLow + intercept;
    const double energyHigh = slope * adcHigh + intercept;

    const double yMax = hist.GetMaximum() * 1.15; // this sets space between tallest bin and upper axis
    if (yMax <= 0) return;

    hist.SetMaximum(yMax);

    // Create the seconday axis
    auto* energyAxis = new TGaxis(adcLow, yMax,
                                  adcHigh, yMax,
                                  energyLow,
                                  energyHigh,
                                  510,
                                  "-");
    energyAxis->SetTitle("Energy [keV]");
    energyAxis->SetTitleSize(0.035);
    energyAxis->SetLabelSize(0.03);
    energyAxis->SetTitleOffset(1.0);

    // Add axis to the histogram
    hist.GetListOfFunctions()->Add(energyAxis);
}

// Used to zoom into an expected energy peak - general format
void DqmStm::zoomIntoExpectedPeak(TH1D& plot, const TH1D& phSpectrum,double energyPeak, double slope, double intercept,
                                  double expResolution) {
    plot.Add(&phSpectrum);

    // E = intercept + slope * ADC ; Peak in Energy -> Peak in ADC
    const double adcPeak = (energyPeak - intercept) / slope;

    // Expected Resoluion varies
    const double sigmaE   = expResolution * energyPeak / 2.355; 
    const double sigmaADC = sigmaE / std::abs(slope);

    // This is the window around the peak
    plot.GetXaxis()->SetRangeUser(adcPeak - 12 * sigmaADC,
                                  adcPeak + 12 * sigmaADC);
}

// Used to zoom into intrinsict radioactive peaks in LaBr detector
void DqmStm::zoomInto138LaPeaks(const double slope, const double intercept, double expResolution) {
    _ph138La->Add(_phSpectrumLaBr);
    const double energyPeak1 = 1436.0;
    const double energyPeak2 = 1468.0;

    const double adcPeak1 = (energyPeak1 - intercept) / slope;
    const double adcPeak2 = (energyPeak2 - intercept) / slope;

    const double sigmaE1 = expResolution * energyPeak1 / 2.355;
    const double sigmaE2 = expResolution * energyPeak2 / 2.355;

    const double sigmaADC1 = sigmaE1 / std::abs(slope);
    const double sigmaADC2 = sigmaE2 / std::abs(slope);

    _ph138La->GetXaxis()->SetRangeUser(
      adcPeak1 - 12 * sigmaADC1,
      adcPeak2 + 12 * sigmaADC2  
    );
}

void DqmStm::fitHPGeCrystalBall() {
    // Use the tallest bin as the initial baseline estimate.
    const int peakBin = _rawADCHPGe->GetMaximumBin();
    const double mu0 = _rawADCHPGe->GetBinCenter(peakBin);
    const double height0 = _rawADCHPGe->GetBinContent(peakBin);

    // Include more of the low-ADC side so the fit can see the tail.
    TF1 baseline("hpgeRawBaseline", "crystalball", mu0 - 200.0, mu0 + 100.0);

    // Parameters: height, mean, sigma, alpha (tail onset), n (tail exponent).
    baseline.SetParameters(height0, mu0, 20.0, 1.5, 3.0);
    baseline.SetParLimits(2, 0.5, 100.0);  // Positive Gaussian width, in ADC
    baseline.SetParLimits(3, 0.1, 10.0);   // Positive alpha selects a left tail
    baseline.SetParLimits(4, 1.01, 50.0);

    auto result = _rawADCHPGe->Fit(&baseline, "QRS0");

    if (int(result) == 0 && result->IsValid()) {
        // Should open the histogram while avoiding creating another root canvas
        if (auto* displayPtr = _rawADCHPGe->GetFunction("hpgeRawBaseline")) { // Seeing if you can get a pointer to fitted function
            displayPtr->ResetBit(TF1::kNotDraw);
            _rawADCHPGe->SetStats(false);
            // Upper left leaves the peak visible on the right of your plot.
            auto* box = new TPaveText(0.12, 0.74, 0.43, 0.89, "NDC");
            box->SetFillColor(kWhite);
            box->SetTextAlign(12);
            box->SetTextFont(42);
            box->SetTextSize(0);
            box->SetBorderSize(1);
            box->AddText(Form("#mu = %.2f ADC", displayPtr->GetParameter(1)));
            box->AddText(Form("#sigma = %.2f ADC", displayPtr->GetParameter(2)));
            box->AddText(Form("#chi^{2}/NDF = %.1f / %d", displayPtr->GetChisquare(), displayPtr->GetNDF()));
            _rawADCHPGe->GetListOfFunctions()->Add(box);
        }
    }

}

void DqmStm::fitLaBrGaussian() {
    const int peakBin = _rawADCLaBr->GetMaximumBin();
    const double mu0 = _rawADCLaBr->GetBinCenter(peakBin);
    const double height0 = _rawADCLaBr->GetBinContent(peakBin);
    const double sigma0 = _rawADCLaBr->GetStdDev();
    if (height0 > 0 && sigma0 > 0) {
        TF1 core("labrBaseLineCore", "gaus", mu0 - 2*sigma0, mu0 + 2*sigma0);
        core.SetParNames("Amplitude", "Baseline", "Noise");
        core.SetParameters(height0,mu0,sigma0);

        auto first = _rawADCLaBr->Fit(&core, "BQRSN0");  // N: don't store the trial fit 

        if (int(first) == 0 && first->IsValid()) {
            const double mu1 = core.GetParameter(1);
            const double sigma1 = std::abs(core.GetParameter(2));

            core.SetRange(mu1 - 3*sigma1, mu1 + 3*sigma1);
            auto finalFit = _rawADCLaBr->Fit(&core, "BQRS0");
            if (int(finalFit) == 0 && finalFit->IsValid()) {
                // Should allow the fit to be displayed when opening the histogram
                if (auto* displayPtr = _rawADCLaBr->GetFunction("labrBaseLineCore")) {
                    displayPtr->ResetBit(TF1::kNotDraw);
                    _rawADCLaBr->SetStats(false);
                    auto* box = new TPaveText(0.12,0.74,0.43,0.89, "NDC");
                    box->SetFillColor(kWhite);
                    box->SetTextAlign(12);
                    box->SetTextFont(42);
                    box->SetTextSize(0);
                    box->SetBorderSize(1);
                    box->AddText(Form("#mu  = %.2f ADC", displayPtr->GetParameter(1)));
                    box->AddText(Form("#sigma = %.2f ADC", displayPtr->GetParameter(2)));
                    box->AddText(Form("#chi^{2}/NDF = %.1f / %d", displayPtr->GetChisquare(), displayPtr->GetNDF()));
                    _rawADCLaBr->GetListOfFunctions()->Add(box);
                }
            }
        }
    }
}

// Fit Peaks
void DqmStm::fitHPGe662() {
    const double hpgeSlope     = _conf.HPGeSlope();
    const double hpgeIntercept = _conf.HPGeIntercept();
    auto* axis = _ph662HPGe->GetXaxis();
    const int firstBin = axis->GetFirst();
    const int lastBin = axis->GetLast();
    
    // Fit Gauss
    TF1 peak("hpge662Gaussian", "gaus", axis->GetBinLowEdge(firstBin), axis->GetBinUpEdge(lastBin));
    auto trial = _ph662HPGe->Fit(&peak,"QRS0");

    // This validates whether a fit was succesful
    // In the future we need a way to determine if the fit is physically significant -> actual peak vs noise
    if (int(trial) == 0 && trial->IsValid()) {
        const double mu    = peak.GetParameter(1);
        const double sigma = std::abs(peak.GetParameter(2));
        const double low   = mu - 3.0 * sigma;
        const double high  = mu + 3.0 * sigma;

        // Match the notebook: include a bin when its center is inside the window.
        double gross = 0.0;
        for (int bin = firstBin; bin <= lastBin; ++bin) {
            const double adc = axis->GetBinCenter(bin);
            if (low <= adc && adc <= high) {
                gross += _ph662HPGe->GetBinContent(bin);
            }
        }

        // Convert the measured width to keV before calculating energy resolution.
        const double fwhmKeV = 2.355 * sigma * std::abs(hpgeSlope);
        const double energyKeV = hpgeSlope * mu + hpgeIntercept;
        const double resolutionPct = 100.0 * fwhmKeV / energyKeV;

        // Display the function
        if (auto* displayPtr = _ph662HPGe->GetFunction("hpge662Gaussian")) {
            displayPtr->ResetBit(TF1::kNotDraw);
            _ph662HPGe->SetStats(false);
            auto* box = new TPaveText(0.57, 0.53, 0.88, 0.89, "NDC");
            box->SetFillColor(kWhite);
            box->SetTextAlign(12);
            box->SetTextFont(42);
            box->SetTextSize(0);
            box->SetBorderSize(1);
            box->AddText(Form("#mu = %.2f ADC", displayPtr->GetParameter(1)));
            box->AddText(Form("#sigma = %.2f ADC", displayPtr->GetParameter(2)));
            box->AddText(Form("FWHM = %.2f keV (%.2f%%)", fwhmKeV, resolutionPct));
            box->AddText(Form("#chi^{2}/NDF = %.1f / %d", displayPtr->GetChisquare(), displayPtr->GetNDF()));
            box->AddText(Form("Window = %.1f to %.1f ADC", low, high));
            box->AddText(Form("Gross = %.0f pulses", gross));
            _ph662HPGe->GetListOfFunctions()->Add(box);
        }
    }

}

void DqmStm::fitLaBr344() {
    const double labrSlope     = _conf.LaBrSlope();
    const double labrIntercept = _conf.LaBrIntercept();

    auto* axis = _ph344LaBr->GetXaxis();
    const int firstBin = axis->GetFirst();
    const int lastBin = axis->GetLast();

    // Fit Gauss with linear background
    TF1 peak("labr344Peak", "gaus(0) + pol1(3)", axis->GetBinLowEdge(firstBin), axis->GetBinUpEdge(lastBin));
    peak.SetParameters(39.0,975.0,18.0,64.0,0.0); // An initial guess -> can be improved
    auto trial = _ph344LaBr->Fit(&peak, "QRS0");

    if (int(trial) == 0 && trial->IsValid()) {
        const double mu = peak.GetParameter(1);
        const double sigma = std::abs(peak.GetParameter(2));

        auto* background = new TF1("labr344Background", "pol1", peak.GetXmin(), peak.GetXmax());
        background->SetParameters(peak.GetParameter(3),  // fitted intercept
                                  peak.GetParameter(4)); // fitted slope
        background->SetLineColor(kBlack);
        background->SetLineStyle(2);  // dashed
        _ph344LaBr->GetListOfFunctions()->Add(background);

        // Find counts
        double gross = 0.0;
        double estimatedBackground = 0.0;
        const double lowIntLim  = mu - 3 * sigma;
        const double highIntLim = mu + 3 * sigma;

        for (int bin = firstBin ; bin <= lastBin ; ++bin) {
            const double adc = _ph344LaBr->GetBinCenter(bin);
            if (adc < lowIntLim || highIntLim < adc) continue; // make sure its within 3 sigma window
            gross += _ph344LaBr->GetBinContent(bin);
            estimatedBackground += background->Eval(adc);
        }
        const double net = gross - estimatedBackground;
        const double fwhmKeV = 2.355 * sigma * std::abs(labrSlope);
        const double energyKeV = labrSlope * mu + labrIntercept;
        const double resolutionPct = 100.0 * fwhmKeV / energyKeV;

        // Display the fit
        if (auto* displayPtr = _ph344LaBr->GetFunction("labr344Peak")) {
            displayPtr->ResetBit(TF1::kNotDraw);

            _ph344LaBr->SetStats(false);
            auto* box = new TPaveText(0.12, 0.53, 0.43, 0.89, "NDC");
            box->SetFillColor(kWhite);
            box->SetTextAlign(12);
            box->SetTextFont(42);
            box->SetTextSize(0);
            box->SetBorderSize(1);
            box->AddText(Form("#mu = %.2f ADC", displayPtr->GetParameter(1)));
            box->AddText(Form("#sigma = %.2f ADC", displayPtr->GetParameter(2)));
            box->AddText(Form("FWHM = %.2f keV (%.2f%%)", fwhmKeV, resolutionPct));
            box->AddText(Form("#chi^{2}/NDF = %.1f / %d", displayPtr->GetChisquare(), displayPtr->GetNDF()));
            box->AddText(Form("Window = %.1f to %.1f ADC", lowIntLim, highIntLim));
            box->AddText(Form("Gross = %.0f pulses", gross));
            box->AddText(Form("Est. background = %.1f pulses", estimatedBackground));
            box->AddText(Form("Net = %.1f pulses", net));
            _ph344LaBr->GetListOfFunctions()->Add(box);
        }
    }

}

void DqmStm::fitLaBrDoublePeak() {
    const double labrSlope     = _conf.LaBrSlope();
    const double labrIntercept = _conf.LaBrIntercept();
    auto* axis = _ph138La->GetXaxis();
    const int firstBin = axis->GetFirst();
    const int lastBin  = axis->GetLast();
    const double fitlow = axis->GetBinLowEdge(axis->GetFirst());
    const double fitHigh = axis->GetBinUpEdge(axis->GetLast());
    TF1 doublet("labr138doublet", "gaus(0) + gaus(3) + pol1(6)", fitlow,fitHigh);
            
    // Starting centroids
    const double mu1 = (1436.0 - labrIntercept) / labrSlope;
    const double mu2 = (1468.0 - labrIntercept) / labrSlope;

    // starting sigmas 
    const double sigma1 = 0.03 * 1436.0 / (2.355 * std::abs(labrSlope));
    const double sigma2 = 0.03 * 1468.0 / (2.355 * std::abs(labrSlope));

    const double bkg0 = 0.5 * (_ph138La->GetBinContent(axis->GetFirst()) + _ph138La->GetBinContent(axis->GetLast()));

    const double height1 = _ph138La->GetBinContent(axis->FindBin(mu1)) - bkg0;
    const double height2 = _ph138La->GetBinContent(axis->FindBin(mu2)) - bkg0;

    doublet.SetParameters(height1,mu1,sigma1,  // 0,1,2 : First Gausian Results
                          height2,mu2,sigma2,  // 3,4,5 : Second Gaussian Results
                          bkg0, 0.0);          // 6, 7 : Intercept and slope
    auto doubleFit = _ph138La->Fit(&doublet, "QRS0");
    if (int(doubleFit) == 0 && doubleFit->IsValid()) {
        auto *background = new TF1("labr138background", "pol1", doublet.GetXmin(), doublet.GetXmax());
        background->SetParameters(doublet.GetParameter(6), doublet.GetParameter(7));
        background->SetLineColor(kBlack);
        background->SetLineStyle(2);
        _ph138La->GetListOfFunctions()->Add(background);

        // Find gross and net counts
        double gross = 0.0;
        double estimatedBackground = 0.0;
        const double lowIntLim = doublet.GetParameter(1) - 3 * std::abs(doublet.GetParameter(2));
        const double highIntLim = doublet.GetParameter(4) + 3 * std::abs(doublet.GetParameter(5));
        for (int bin = firstBin; bin <= lastBin; ++bin) {
            const double adc = _ph138La->GetBinCenter(bin);
            if (adc < lowIntLim || highIntLim < adc) continue;
            gross += _ph138La->GetBinContent(bin);
            estimatedBackground += background->Eval(adc);
        }
        const double net = gross - estimatedBackground;

        // Display Results
        if (auto* displayPtr = _ph138La->GetFunction("labr138doublet")) {
            displayPtr->ResetBit(TF1::kNotDraw);
            _ph138La->SetStats(false);
            auto* box = new TPaveText(0.62,0.48,0.89,0.89,"NDC");
            box->SetFillColor(kWhite);
            box->SetTextAlign(12);
            box->SetTextFont(42);
            box->SetTextSize(0);
            box->SetBorderSize(1);
            box->AddText(Form("#mu 1 = %.2f ADC", displayPtr->GetParameter(1)));
            box->AddText(Form("#sigma 1 = %.2f ADC", displayPtr->GetParameter(2)));
            box->AddText(Form("#mu 2 = %.2f ADC", displayPtr->GetParameter(4)));
            box->AddText(Form("#sigma 2 = %.2f ADC",displayPtr->GetParameter(5)));
            box->AddText(Form("#chi^{2}/NDF = %.1f/ %1d", displayPtr->GetChisquare(),doublet.GetNDF()));
            box->AddText(Form("Gross = %0.f pulses", gross));
            box->AddText(Form("Est. Background = %.1f pulses", estimatedBackground));
            box->AddText(Form("Net = %.1f pulses", net));
            _ph138La->GetListOfFunctions()->Add(box);
        
        }
    }
}

// Initialize the Histograms
// -------------------------
void DqmStm::beginJob() {
    art::ServiceHandle<art::TFileService> tfs;

    // Histogram update version
    _hVer = tfs->make<TH1D>("Ver", "Version Number", 100, 0, 100);

    // Need to find a way to run these if we are only saving ph digis and frag summaries
    if (!_conf.rawHPGeTag().empty()){
        _rawDigisPerEwtHPGe = tfs->make<TH1D>(
            "RawDigisPerEwtHPGe",
            "HPGe Raw Digis per EWT;Raw Waveform Digis per EWT;EWTs",
            10, 0, 10
        );

        _rawADCHPGe = tfs->make<TH1D>(
            "RawADCHPGe",
            "HPGe Raw ADC;ADC;Samples",
            2000, -1500, 500
        );
    }

    if (!_conf.rawLaBrTag().empty()){
        _rawDigisPerEwtLaBr = tfs->make<TH1D>(
            "RawDigisPerEwtLaBr",
            "LaBr Raw Digis per EWT;Raw Waveform Digis per EWT;EWTs",
            10, 0, 10
        );

        _rawADCLaBr = tfs->make<TH1D>(
            "RawADCLaBr",
            "LaBr Raw ADC;ADC;Samples",
            2000, -1500, 500
        );
    }

    // Can be potentially used to match up wit ph?
    if (!_conf.zsHPGeTag().empty()){
        _zsDigisPerEwtHPGe = tfs->make<TH1D>(
            "ZSDigisPerEwtHPGe",
            "HPGe ZS Digis per EWT;ZS Waveform Digis per EWT;EWTs",
            10, 0, 10
        );

        _zsADCHPGe = tfs->make<TH1D>(
            "ZSADCHPGe",
            "HPGe ZS ADC;ADC;Samples",
            600, -500, 100
        );
    }

    if (!_conf.zsLaBrTag().empty()) {
        _zsDigisPerEwtLaBr = tfs->make<TH1D>(
            "ZSDigisPerEwtLaBr",
            "LaBr ZS Digis per EWT;ZS Waveform Digis per EWT;EWTs",
            10, 0, 10
        );

        _zsADCLaBr = tfs->make<TH1D>(
            "ZSADCLaBr",
            "LaBr ZS ADC;ADC;Samples",
            600, -500, 100
        );
    }


    if (!_conf.phHPGeTag().empty()) {
        _phDigisPerEwtHPGe = tfs->make<TH1D>(
            "PHDigisPerEwtHPGe",
            "HPGe PH Digis per EWT;PH Digis per EWT;EWTs",
            10, 0, 10
        );

        _phSpectrumHPGe = tfs->make<TH1D>(
            "PHSpectrumHPGe",
            "HPGe Pulse-Height Spectrum;Pulse Height;Entries",
            12000, 0, 12000
        );

        _ph344HPGe = tfs->make<TH1D>(
            "PHSpectrumHPGe344",
            "HPGe 344 keV region;Pulse Height [ADC]; Pulses/bin",
            12000,0,12000
        );

        _ph662HPGe = tfs->make<TH1D>(
            "PHSpectrumHPGe662",
            "HPGe 662 keV region;Pulse Height [ADC]; Pulses/bin",
            12000,0,12000
        );

    }

    // Pulse-Height LaBr
    if (!_conf.phLaBrTag().empty()) {
        _phDigisPerEwtLaBr = tfs->make<TH1D>(
            "PHDigisPerEwtLaBr",
            "LaBr PH Digis per EWT;PH Digis per EWT;EWTs",
            10, 0, 10
        );

        _phSpectrumLaBr = tfs->make<TH1D>(
            "PHSpectrumLaBr",
            "LaBr Pulse-Height Spectrum;Pulse Height;Entries",
            12000, 0, 12000
        );

        _ph344LaBr = tfs->make<TH1D>(
            "PHSpectrumLaBr344",
            "LaBr 344 keV region;Pulse Height [ADC]; Pulses/bin",
            12000,0,12000
        );

        _ph662LaBr = tfs->make<TH1D>(
            "PHSpectrumLaBr662",
            "LaBr 662 keV region;Pulse Height [ADC]; Pulses/bin",
            12000,0,12000
        );

        _ph138La = tfs->make<TH1D>(
            "PHSpectrumLaBr138",
            "LaBr ^{138}La Region;Pulse Height [ADC]; Pulses/bin",
            12000,0,12000
        );
    }

    // Fragment Summaries HPGe
    if (!_conf.HPGefragSummaryTag().empty()) {

        _hNContainerFragsHPGe = tfs->make<TH1D>(
            "NContainerFragsHPGe",
            "HPGe Container Fragments;"
            "Container Fragments per art Event;"
            "art Events",
            5, -0.5, 4.5
        );

        _hNTotalInnerFragsHPGe = tfs->make<TH1D>(
            "NTotalInnerFragsHPGe",
            "HPGe Inner Fragments;"
            "Inner Fragments per art Event;"   
            "art Events",
            1500, 0, 1500
        );

        _fragStatusHPGe = tfs->make<TH2D>(
            "FragmentStatusHPGe",
            "HPGe Fragment Status;Status;Data Type",
            3, 0.5, 3.5,
            3, 0.5, 3.5
        );

        configureFragmentStatus(_fragStatusHPGe);
    }

    // Fragment Summaries LaBr
    if (!_conf.LaBrfragSummaryTag().empty()) {

        _hNContainerFragsLaBr = tfs->make<TH1D>(
            "NContainerFragsLaBr",
            "LaBr Container Fragments;"
            "Container Fragments per art Event;"
            "art Events",
            5, -0.5, 4.5
        );

        _hNTotalInnerFragsLaBr = tfs->make<TH1D>(
            "NTotalInnerFragsLaBr",
            "LaBr Inner Fragments;"
            "Inner Fragments per art Event;"
            "art Events",
            1500, 0, 1500
        );

        _fragStatusLaBr = tfs->make<TH2D>(
            "FragmentStatusLaBr",
            "LaBr Fragment Status;Status;Data Type",
            3, 0.5, 3.5,
            3, 0.5, 3.5
        );

        configureFragmentStatus(_fragStatusLaBr);
    }
}


// Filling the histograms
//------------------------------------------------------------------
void DqmStm::analyze(const art::Event& event) {
    _hVer->Fill(1.0); // Update when histogram definitions change
    
    // Raw Fills
    if (!_conf.rawHPGeTag().empty()) {
        auto rawDigiHandle = event.getValidHandle<STMWaveformDigiCollectionMap>(_conf.rawHPGeTag());
        for (const auto& mu2e_evt : *rawDigiHandle) {
            const auto& rawDigis = mu2e_evt.second;
            _rawDigisPerEwtHPGe->Fill(rawDigis.size());
            for (const auto& digi : rawDigis) {
                for (const auto& adc : digi.adcs()) {
                    _rawADCHPGe->Fill(adc);
                }
            }
        }
    }

    if (!_conf.rawLaBrTag().empty()) {
        auto rawDigiHandle = event.getValidHandle<STMWaveformDigiCollectionMap>(_conf.rawLaBrTag());
        for (const auto& mu2e_evt : *rawDigiHandle) {
            const auto& rawDigis = mu2e_evt.second;
            _rawDigisPerEwtLaBr->Fill(rawDigis.size());
            for (const auto& digi : rawDigis) {
                for (const auto& adc : digi.adcs()) {
                    _rawADCLaBr->Fill(adc);
                }
            }
        }
    }

    // ZS Fills
    if (!_conf.zsHPGeTag().empty()) {
        auto zsDigiHandle = event.getValidHandle<STMWaveformDigiCollectionMap>(_conf.zsHPGeTag());
        for (const auto& mu2e_evt : *zsDigiHandle) {
            const auto& zsDigis = mu2e_evt.second;
            _zsDigisPerEwtHPGe->Fill(zsDigis.size());           
            for (const auto& digi : zsDigis) {
                for (const auto& adc : digi.adcs()) {
                    _zsADCHPGe->Fill(adc);
                }
            }
        }
    }

    if (!_conf.zsLaBrTag().empty()) {
    auto zsDigiHandle = event.getValidHandle<STMWaveformDigiCollectionMap>(_conf.zsLaBrTag());
        for (const auto& mu2e_evt : *zsDigiHandle) {
            const auto& zsDigis = mu2e_evt.second;
            _zsDigisPerEwtLaBr->Fill(zsDigis.size());
            for (const auto& digi : zsDigis) {
                for (const auto& adc : digi.adcs()) {
                    _zsADCLaBr->Fill(adc);
                }
            }
        }
    }

    // PH Fills
    if (!_conf.phHPGeTag().empty()) {
        auto phDigiHandle = event.getValidHandle<STMPHDigiCollectionMap>(_conf.phHPGeTag());
        for (const auto& mu2e_evt : *phDigiHandle) {
            const auto& phDigis = mu2e_evt.second;
            _phDigisPerEwtHPGe->Fill(phDigis.size());
            for (const auto& digi : phDigis) {
                const auto ph = digi.energy() * -1;
                _phSpectrumHPGe->Fill(ph);
            }
        }
    }


    if (!_conf.phLaBrTag().empty()) {
        auto phDigiHandle = event.getValidHandle<STMPHDigiCollectionMap>(_conf.phLaBrTag());
        for (const auto& mu2e_evt : *phDigiHandle) {
            const auto& phDigis = mu2e_evt.second;
            _phDigisPerEwtLaBr->Fill(phDigis.size());
            for (const auto& digi : phDigis) {
                const auto ph = digi.energy() * -1;
                _phSpectrumLaBr->Fill(ph);
            }
        }
    }
    
    // Fragment Summaries
    if (!_conf.HPGefragSummaryTag().empty()) {
        auto summaryHandle = event.getValidHandle<STMFragmentSummaryCollection>(_conf.HPGefragSummaryTag());
        for (const auto& summary : *summaryHandle) {
            _hNContainerFragsHPGe->Fill(summary.nContainerFrags());
            _hNTotalInnerFragsHPGe->Fill(summary.nInnerFrags());

            fillFragmentStatus(_fragStatusHPGe, summary);
        }
    }

    if (!_conf.LaBrfragSummaryTag().empty()) {
        auto summaryHandle =event.getValidHandle<STMFragmentSummaryCollection>(_conf.LaBrfragSummaryTag());
        for (const auto& summary : *summaryHandle) {
            _hNContainerFragsLaBr->Fill(summary.nContainerFrags());
            _hNTotalInnerFragsLaBr->Fill(summary.nInnerFrags());
            fillFragmentStatus(_fragStatusLaBr, summary);
        }
    }
}

// Fit around peaks to get number of events in signal
// ---------------------------------------------------
void DqmStm::endJob() {

    // Raw Waveform Fits
    // -----------------
    if (_rawADCHPGe && _rawADCHPGe->GetEntries() > 0) {
        fitHPGeCrystalBall();
    }
    if (_rawADCLaBr && _rawADCLaBr->GetEntries() > 0) {
        fitLaBrGaussian();
    }

    // HPGe Pulse-Height Fits
    // ----------------------
    
    if (_phSpectrumHPGe) {
        // Add axis to the ph
        addEnergyAxis(*_phSpectrumHPGe, _conf.HPGeSlope(), _conf.HPGeIntercept());
        
        // Zoom into Peaks of Interest
        zoomIntoExpectedPeak(*_ph344HPGe, *_phSpectrumHPGe, 344.0, _conf.HPGeSlope(), _conf.HPGeIntercept(), 0.003);
        addEnergyAxis(*_ph344HPGe, _conf.HPGeSlope(), _conf.HPGeIntercept());
        zoomIntoExpectedPeak(*_ph662HPGe, *_phSpectrumHPGe, 662.0, _conf.HPGeSlope(), _conf.HPGeIntercept(), 0.003);
        addEnergyAxis(*_ph662HPGe, _conf.HPGeSlope(), _conf.HPGeIntercept());

        // Perform Fits 
        fitHPGe662();
    }

    // LaBr Pulse-Height Fits
    // ----------------------
    if (_phSpectrumLaBr) {
        addEnergyAxis(*_phSpectrumLaBr, _conf.LaBrSlope(), _conf.LaBrIntercept());
        
        // Zoom into Peaks
        zoomIntoExpectedPeak(*_ph344LaBr, *_phSpectrumLaBr, 344.0, _conf.LaBrSlope(), _conf.LaBrIntercept(), 0.03);
        addEnergyAxis(*_ph344LaBr, _conf.LaBrSlope(), _conf.LaBrIntercept());
        zoomIntoExpectedPeak(*_ph662LaBr, *_phSpectrumLaBr, 662.0, _conf.LaBrSlope(), _conf.LaBrIntercept(), 0.03);
        addEnergyAxis(*_ph662LaBr, _conf.LaBrSlope(), _conf.LaBrIntercept());
        zoomInto138LaPeaks(_conf.LaBrSlope(), _conf.LaBrIntercept(), 0.03);
        addEnergyAxis(*_ph138La, _conf.LaBrSlope(), _conf.LaBrIntercept());

        // Perform Fits
        fitLaBr344();
        fitLaBrDoublePeak();

    }
}


} // namespace mu2e

DEFINE_ART_MODULE(mu2e::DqmStm)