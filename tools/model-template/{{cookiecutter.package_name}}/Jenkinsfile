/* This Jenkinsfile simply loads the `reusable_pipeline` pipeline from the
vivarium-build-utils package, which lives at ``libs/build-utils/`` inside the
``ihmeuw/vivarium-suite`` monorepo (https://github.com/ihmeuw/vivarium-suite).

vivarium-build-utils is loaded as a Jenkins shared library
(https://www.jenkins.io/doc/book/pipeline/shared-libraries/).
Jenkins shared library convention dictates that importable modules must be stored
in the 'vars' folder.

Jenkins shared libraries can be configured in the Jenkins UI:
* Manage Jenkins
  * Configure System
    * Global Pipeline Libraries section
      * Library subsection
        * Name: The Name for the lib
        * Version: The branch you want to use. Throws an error
                   for nonexistent branches.
        * Project Repository: Url to the shared lib
        * Credentials: SSH key to access the repo

Note that updating the shared repo will take effect on the next pipeline invocation.
*/ 

// Load the get_vbu_version function from build-utils/bootstrap/
// (the directory to load from is defined in the Jenkins shared library configuration)
@Library("get_vbu_version@main") _

// Load the full vivarium_build_utils library at the expected version
library("vivarium_build_utils@${get_vbu_version()}")

reusable_pipeline(
    // Build the environment from uv.lock instead of a conda environment.
    uv_lock: true,
    scheduled_branches: [
      // Add additional branches for cron jobs below.
      // Note: Newly added branches will require a manual trigger of the first build 
      // for subsequent scheduled builds to run.
      'main'
    ],
)
