//
// analyzer module producing DQM histograms for STM subsystem
//
//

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
  };
  typedef art::EDAnalyzer::Table<Config> Parameters;

  explicit DqmStm(const Parameters& conf);
  virtual ~DqmStm() {}

  virtual void beginJob();
  virtual void endJob(){};
  virtual void analyze(const art::Event& e);

private:
  Config _conf;
  /* === STM data structure ===
    Each art event cotains detector container fragments
    Each container fragments holds many STM inner fragments
    The Raw inner fragment stores EWT information
    RAw -> ZS -> PH represents the STM data stages
    One set corresponds to one EWT
  */ 

  //Version number tracked
  TH1D* _hVer;

  // Container and Inner Frag Counts
  TH1D* _hNContainerFragsHPGe;
  TH1D* _hNTotalInnerFragsHPGe;
  TH1D* _hNContainerFragsLaBr;
  TH1D* _hNTotalInnerFragsLaBr;

  //Raw
  TH1D* _rawDigisPerEwtHPGe;
  TH1D* _rawDigisPerEwtLaBr;
  TH1D* _rawADCHPGe;
  TH1D* _rawADCLaBr;

  //ZS
  TH1D* _zsDigisPerEwtHPGe;
  TH1D* _zsDigisPerEwtLaBr;
  TH1D* _zsADCHPGe;
  TH1D* _zsADCLaBr;

  // PH digis
  // display spectrum 
  TH1D* _phDigisPerEwtHPGe;
  TH1D* _phDigisPerEwtLaBr;
  TH1D* _phSpectrumHPGe;
  TH1D* _phSpectrumLaBr;

  // Summary status 
  TH2D* _fragStatusHPGe;
  TH2D* _fragStatusLaBr;
  void configureFragmentStatus(TH2D* hist);
  void fillFragmentStatus(TH2D* hist, const STMFragmentSummary& summary);
};

//--------------------------------------------------------------
  // Configrues fcl to local variables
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

//--------------------------------------------------------------
// Helper functions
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
    // using fragment counts as weights.
    hist->SetStats(false);
    hist->SetOption("COLZ TEXT");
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

//---------------------------------------------------------------
  // makes the hist -> working with _hNPH and _hPulseHeights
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
        500, -250, 250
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
        500, -250, 250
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

    // Main DQM focus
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
    }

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
    }

    // Fragment Summaries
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

//------------------------------------------------------------------
  // Filling the histograms
void DqmStm::analyze(const art::Event& event) {
    _hVer->Fill(0.0);
    
    // Raw Fills
    if (!_conf.rawHPGeTag().empty()) {
        auto rawDigiHandle = event.getHandle<STMWaveformDigiCollectionMap>(_conf.rawHPGeTag());
        if (rawDigiHandle.isValid()) {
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
    }

    if (!_conf.rawLaBrTag().empty()) {
        auto rawDigiHandle = event.getHandle<STMWaveformDigiCollectionMap>(_conf.rawLaBrTag());
        if (rawDigiHandle.isValid()) {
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
    }

    // ZS Fills
    if (!_conf.zsHPGeTag().empty()) {
        auto zsDigiHandle = event.getHandle<STMWaveformDigiCollectionMap>(_conf.zsHPGeTag());
        if(zsDigiHandle.isValid()) {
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
    }

    if (!_conf.zsLaBrTag().empty()) {
        auto zsDigiHandle = event.getHandle<STMWaveformDigiCollectionMap>(_conf.zsLaBrTag());
        if(zsDigiHandle.isValid()) {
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
    }

    // PH Fills
    if (!_conf.phHPGeTag().empty()) {
        auto phDigiHandle = event.getValidHandle<STMPHDigiCollectionMap>(_conf.phHPGeTag());
        for (const auto& mu2e_evt : *phDigiHandle) {
            const auto& phDigis = mu2e_evt.second;
            _phDigisPerEwtHPGe->Fill(phDigis.size());
            for (const auto& digi : phDigis) {
                _phSpectrumHPGe->Fill(digi.energy() * -1);
            }
        }
    }


    if (!_conf.phLaBrTag().empty()) {
        auto phDigiHandle = event.getValidHandle<STMPHDigiCollectionMap>(_conf.phLaBrTag());
        for (const auto& mu2e_evt : *phDigiHandle) {
            const auto& phDigis = mu2e_evt.second;
            _phDigisPerEwtLaBr->Fill(phDigis.size());
            for (const auto& digi : phDigis) {
                _phSpectrumLaBr->Fill(digi.energy() * -1);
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

} // namespace mu2e

DEFINE_ART_MODULE(mu2e::DqmStm)

