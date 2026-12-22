#pragma once

#include <unordered_map>
#include <map>
#include <functional>
#include <string>
#include <vector>
#include <thread>
#include <atomic>
#include <mutex>
#include <set>
#include <csignal>
#include <sys/wait.h>

#include "GRAMS_TOF_DAQManager.h"
#include "GRAMS_TOF_CommandCodec.h"
#include "GRAMS_TOF_PythonIntegration.h"
#include "GRAMS_TOF_Analyzer.h"
#include "GRAMS_TOF_EventClient.h"

class GRAMS_TOF_SystemEventListener {
public:
    virtual ~GRAMS_TOF_SystemEventListener() = default;
    virtual void onNetworkResetRequested() = 0;
};

class GRAMS_TOF_CommandDispatch {
public:
    GRAMS_TOF_CommandDispatch(GRAMS_TOF_PythonIntegration& pyint, 
                              GRAMS_TOF_Analyzer& analyzer,
                              GRAMS_TOF_EventClient& eventClient,
                              GRAMS_TOF_SystemEventListener& listener);
    ~GRAMS_TOF_CommandDispatch();

    using CommandArgs = std::vector<uint32_t>;
    using CommandHandler = std::function<bool(const CommandArgs&)>;
    bool dispatch(TOFCommandCode code, const CommandArgs& argv);

private:
    GRAMS_TOF_PythonIntegration& pyint_;
    GRAMS_TOF_Analyzer& analyzer_;
    GRAMS_TOF_EventClient& eventClient_;
    GRAMS_TOF_SystemEventListener& listener_;

    std::unordered_map<TOFCommandCode, CommandHandler> table_;

    // Thread and control for DAQ run
    std::thread daqThread_;
    std::atomic<bool> daqRunning_{false};
    std::mutex daqMutex_;

    // One macro step: a command with its own arguments
    struct MacroStep {
        TOFCommandCode code;
        CommandArgs args;
        MacroStep(TOFCommandCode c, CommandArgs a = {}) : code(c), args(std::move(a)) {}
    };

    // Managed Background Process Tracking
    struct BackgroundTask {
        TOFCommandCode commandCode;
        std::function<void(bool success)> postCompletionCallback;
        bool sendCallback{true};
    };
    // Unified managed process registry map
    std::unordered_map<pid_t, BackgroundTask> activeBackgroundTasks_;
    std::mutex pidMutex_;

    // Helper to launch and track background scripts
    bool executeManagedBackground(
      TOFCommandCode code, 
      const std::string& scriptName, 
      const std::vector<std::string>& args, 
      std::function<void(bool)> postCompletionCallback = nullptr, 
      bool sendCallback = true,
      const std::string& interpreter = "python3");

    // Monitor Thread to watch background PIDs
    std::thread monitorThread_;
    std::atomic<bool> monitorRunning_{false};
    void runMonitorThread();

    // Loop Thread
    std::atomic<bool> macroLoopRunning_{false};
    std::thread macroLoopThread_;

    // ASIC Temperature Recording Thread
    std::thread tempRecordThread_;
    std::atomic<bool> tempRecordRunning_{false};

    void startTempRecord(double intervalSec);
    void stopTempRecord();

    // Run duration (sec)
    std::atomic<double> sipmDataAcquisitionTime_{300.0}; 

    // Send Callback
    void sendStatusCallback(TOFCommandCode code, uint32_t status);
    bool executeSimpleCommand(TOFCommandCode code, std::function<bool()> func);
    bool executeMacroSequence(const std::string& macroName, 
                              const std::string& vaultSubDir, 
                              const std::vector<TOFCommandCode>& sequence);
    // Same as executeMacroSequence, but every step carries its own arguments
    bool executeMacroSteps(const std::string& macroName,
                           const std::string& vaultSubDir,
                           const std::vector<MacroStep>& steps);

    // Generic threshold-scan framework. It does not know what the macro does.
    //  - The scan points (T1/T2/E value lists, loop order) come from <config dir>/threshold_scan.ini.
    //  - For every selected point the macro 'sequence' runs once, in its own vault directory
    //    <vaultSubDir>/<T1>_<T2>_<E> (2 digits each, e.g. 10_05_20).
    //  - ( SET_DISC_THRESHOLD for the point ) is inserted right before 'scanStep' in the macro, so that
    //    steps like MAKE_SIMPLE_DISC_SET_TABLE earlier in the macro cannot overwrite it.
    //  - scanStepArgs(point, settings) builds the arguments of scanStep ('settings' holds all key/value
    //    pairs of threshold_scan.ini); it may throw to reject the settings.
    // t1Filter < 0: all T1 values; otherwise only the points with that T1.
    // firstPoint/numPoints select a range of the (filtered) points (numPoints = 0: to the end).
    struct ScanPoint { size_t index; int t1, t2, e; };
    using ScanSettings = std::map<std::string, std::string>;
    bool executeThresholdScan(const std::string& macroName,
                              const std::string& vaultSubDir,
                              const std::vector<TOFCommandCode>& sequence,
                              TOFCommandCode scanStep,
                              const std::function<CommandArgs(const ScanPoint&, const ScanSettings&)>& scanStepArgs,
                              int t1Filter, size_t firstPoint, size_t numPoints);
    bool executeMacroLoop(const std::string& macroName, 
                          const std::string& vaultSubDir, 
                          const std::vector<TOFCommandCode>& sequence,
                          uint32_t numCycles = 0);

    // Thread function to run DAQ
    void runDAQThread();
};

