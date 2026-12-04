/**
 * Install uv into dir unless dir already has a working uv, and return the path to uv.
 *
 * Runs resources/scripts/install_uv.sh, which downloads the latest uv release only when
 * dir has no working uv. Callers pass a fixed directory that Jenkinsfile.cleanup does
 * not remove (UV_BIN_DIR in reusable_pipeline), so uv is downloaded once per directory:
 * one per build node under /svc-simsci, and one shared directory for Slurm builds. See
 * the script for the rules.
 */
def call(String dir) {
    // The script takes dir as an argument, so write it to a file and run that file.
    String script = "${env.WORKSPACE}@tmp/install_uv.sh"
    writeFile file: script, text: libraryResource('scripts/install_uv.sh')
    sh "bash '${script}' '${dir}'"
    return "${dir}/uv"
}
