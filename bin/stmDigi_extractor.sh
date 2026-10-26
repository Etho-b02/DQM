#!/usr/bin/env bash
#
#bash script prototype to run inspect.fcl
#
# Bryan Gonzalez Arias - June 2026
#
#---------------------------------------
function usage {
    echo "Usage : $0 [-h] -f <FclFile> [-o <OutputDir>]"
    echo "-h : Dispaly this help message"
    echo "-f : Unpacking fcl file"
    echo "-o : Output directory, "
}

#input_dir = ""
#fcl_file = ""
#output_dir = "./stm_unpack_outputs"

file_lists="stmFileLists/juneFilesEdmonds.txt"
fcl_file="Offline/DAQ/test/inspectSTMFile.fcl"
output_dir="./stm_unpack_outputs_Edmonds"
file_path="/exp/mu2e/data/users/edmonds/STM/raw/2026-06-18/"

mkdir -p "$output_dir"
counter=0

while IFS= read -r infile; do
    
    [[ -z "$infile" ]] && continue #reads line by line

    counter=$((counter+1)) 

    logfile="${output_dir}/output_${counter}.log"
    echo "Running file ${counter} : $infile"
    echo "Saving log to: $logfile"

    full_input="${file_path}/${infile}" #Combines both strings
    
    mu2e -c "$fcl_file" -s "$full_input" > "$logfile" 2>&1

    echo "Done with file ${counter}"
    echo

done < "$file_lists"

echo "Finished processesing files."
echo "Logs are in: $output_dir"
